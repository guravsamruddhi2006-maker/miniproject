"""
Financial Document Parser for PDF Annual Reports (Form 10-K / 10-Q).

Extracts financial statement text, tables, and target metrics using pdfplumber
and pypdf. The parser only returns metrics that it can actually find in the
document. Missing metrics are omitted rather than filled with invented values.

Scanned/image-only PDFs are detected and rejected explicitly because OCR is not
implemented in this project.
"""
import os
import re
from typing import Any, Dict, List, Optional, Tuple

from app.services.document_identity import extract_document_identity

# Upload limit. ``app.core.config`` carries the full Phase 5 configuration, so
# the parser reads the same environment variable directly to keep this module
# self-contained for the Phase 4 commit.
MAX_UPLOAD_SIZE_MB = int(os.getenv("MAX_UPLOAD_SIZE_MB", "50"))
MAX_FILE_SIZE_BYTES = MAX_UPLOAD_SIZE_MB * 1024 * 1024

DEFAULT_SCALE = 1_000_000.0
_MIN_YEAR = 1900
_MAX_YEAR = 2100

# Number token: optional opening parenthesis, sign, currency symbol, digits with
# optional thousands separators and decimals, optional closing parenthesis.
NUMBER_TOKEN_RE = re.compile(
    r"(?P<token>(?:\(\s*)?[-\u2212+]?\s*[\$\u20ac\u00a3\u00a5]?\s*"
    r"\d[\d,]*(?:\.\d+)?\s*\)?)"
)

SCALE_PATTERNS = [
    (
        re.compile(
            r"(?:\b(?:in|amounts\s+in|dollars\s+in|figures\s+in|expressed\s+in)\s+"
            r"billions?\b|\(\s*(?:in\s+)?billions?\s*\))",
            re.IGNORECASE,
        ),
        1_000_000_000.0,
    ),
    (
        re.compile(
            r"(?:\b(?:in|amounts\s+in|dollars\s+in|figures\s+in|expressed\s+in)\s+"
            r"millions?\b|\(\s*(?:in\s+)?millions?\s*\))",
            re.IGNORECASE,
        ),
        1_000_000.0,
    ),
    (
        re.compile(
            r"(?:\b(?:in|amounts\s+in|dollars\s+in|figures\s+in|expressed\s+in)\s+"
            r"thousands?\b|\(\s*(?:in\s+)?thousands?\s*\))",
            re.IGNORECASE,
        ),
        1_000.0,
    ),
]

PERIOD_PATTERNS = [
    re.compile(
        r"(?:fiscal|year|period|quarter)\s+ended\s+"
        r"([A-Za-z]+\s+\d{1,2},\s+\d{4})",
        re.IGNORECASE,
    ),
    re.compile(r"as\s+of\s+([A-Za-z]+\s+\d{1,2},\s+\d{4})", re.IGNORECASE),
    re.compile(r"fiscal\s+(?:year\s+)?(\d{4})", re.IGNORECASE),
    re.compile(r"year\s+(\d{4})", re.IGNORECASE),
]

CURRENCY_SYMBOLS = {
    "$": "USD",
    "\u20ac": "EUR",
    "\u00a3": "GBP",
    "\u00a5": "JPY",
}


# Target metric definitions with regex patterns and statement associations.
# Patterns are deliberately specific so that labels such as "deferred revenue"
# or "return on equity" are not mistaken for the primary statement lines.
METRIC_PATTERNS: Dict[str, List[str]] = {
    "Total Revenue": [
        r"\btotal\s+(?:net\s+)?(?:sales|revenues?)\b",
        r"\bnet\s+(?:sales|revenues?)\b",
        r"^\s*(?:sales|revenues?)\b",
        r"\brevenues?\s+from\s+operations\b",
    ],
    "Net Income": [
        r"\bnet\s+(?:income|loss|earnings)\b(?!\s+per\s+share)",
        r"\bnet\s+income\s+attributable\s+to\b",
    ],
    "Operating Cash Flow": [
        r"\bcash\s+(?:provided\s+by|generated\s+by|from|used\s+in)\s+"
        r"operating\s+activities\b",
        r"\bnet\s+cash\s+(?:provided\s+by|from|used\s+in)\s+operating\s+activities\b",
        r"\boperating\s+cash\s+flows?\b",
    ],
    "Total Assets": [
        r"\btotal\s+assets\b",
    ],
    "Total Liabilities": [
        r"\btotal\s+liabilities\b(?!\s+and\s+equity)",
    ],
    "Shareholders' Equity": [
        r"\btotal\s+(?:stockholders'?|shareholders'?)\s+equity\b",
        r"\btotal\s+equity\b",
        r"\b(?:stockholders'?|shareholders'?)\s+equity\b",
    ],
    "Cash and Cash Equivalents": [
        r"\bcash\s+and\s+cash\s+equivalents\b",
        r"\bcash\s+and\s+equivalents\b",
    ],
    "Gross Profit": [
        r"\bgross\s+(?:profit|margin)\b",
    ],
    "Operating Income": [
        r"\boperating\s+(?:income|profit|loss)\b",
        r"\bincome\s+from\s+operations\b",
    ],
    "Diluted EPS": [
        r"\b(?:diluted\s+)?(?:net\s+income\s+per\s+share|"
        r"earnings\s+per\s+(?:common\s+)?share)\s*[-\u2013\u2014:]\s*diluted\b",
        r"\bdiluted\s+(?:earnings\s+per\s+share|eps|per\s+share)\b",
        r"\bper\s+share\s*[-\u2013\u2014:]\s*diluted\b",
    ],
}


def sanitize_filename(filename: str) -> str:
    """
    Sanitizes upload filenames by stripping directory traversal markers,
    path separators, and control characters.
    """
    cleaned = os.path.basename(filename.strip().replace("\\", "/"))
    # Allow alphanumeric, dashes, underscores, and dots only
    cleaned = re.sub(r"[^a-zA-Z0-9_\-\.]", "_", cleaned)
    if not cleaned or cleaned.startswith("."):
        cleaned = f"upload_{cleaned}".lstrip(".")
    if not cleaned.lower().endswith(".pdf"):
        cleaned += ".pdf"
    return cleaned


def validate_pdf_file(file_bytes: bytes, filename: str) -> Tuple[bool, Optional[str]]:
    """
    Validates PDF format, size, and magic bytes.
    """
    if not file_bytes:
        return False, "Invalid document: The uploaded file is empty."

    if len(file_bytes) > MAX_FILE_SIZE_BYTES:
        return (
            False,
            "File size exceeds maximum allowed limit of "
            f"{MAX_UPLOAD_SIZE_MB} MB "
            f"(Current: {len(file_bytes) / 1024 / 1024:.1f} MB).",
        )

    if not file_bytes.startswith(b"%PDF-"):
        return (
            False,
            "Invalid document: File does not have a valid PDF header signature.",
        )

    return True, None


def extract_text_and_tables_from_pdf(file_path: str) -> Dict[str, Any]:
    """
    Extracts text and table rows from a PDF using pdfplumber with fallback to pypdf.
    """
    pages_text: List[Dict[str, Any]] = []
    tables: List[Dict[str, Any]] = []
    pdfplumber_error: Optional[Exception] = None

    try:
        import pdfplumber

        with pdfplumber.open(file_path) as pdf:
            for page_idx, page in enumerate(pdf.pages):
                text = page.extract_text() or ""
                pages_text.append({"page": page_idx + 1, "text": text})

                # Extract tables if present
                page_tables = page.extract_tables()
                if page_tables:
                    for table in page_tables:
                        tables.append({"page": page_idx + 1, "rows": table})
    except Exception as exc:  # corrupt/encrypted PDFs, malformed objects
        pdfplumber_error = exc
        pages_text = []

    # Fall back to pypdf when pdfplumber failed or produced no usable text.
    has_text = any((page.get("text") or "").strip() for page in pages_text)
    if not has_text:
        try:
            import pypdf

            reader = pypdf.PdfReader(file_path)
            fallback_pages: List[Dict[str, Any]] = []
            for page_idx, page in enumerate(reader.pages):
                fallback_pages.append(
                    {
                        "page": page_idx + 1,
                        "text": page.extract_text() or "",
                    }
                )
            if any((page.get("text") or "").strip() for page in fallback_pages):
                pages_text = fallback_pages
        except Exception as pypdf_err:
            if pdfplumber_error is not None:
                raise ValueError(
                    "Unable to read or parse PDF (it may be corrupt or "
                    f"password-protected): {pypdf_err}"
                ) from pypdf_err
            # pdfplumber opened the file but pypdf could not; keep whatever
            # text pdfplumber produced so the caller can decide.

    if not pages_text:
        raise ValueError(
            "Unable to read or parse PDF: the document contains no pages."
        )

    return {"pages": pages_text, "tables": tables}


def _parse_financial_number(num_str: str) -> Optional[float]:
    """
    Cleans financial formatted numbers e.g. '$383,285', '(96,995)', '6.13'
    into floats. Handles accounting parentheses and unicode minus signs.
    """
    s = num_str.strip()
    for symbol in CURRENCY_SYMBOLS:
        s = s.replace(symbol, "")
    s = s.replace(",", "")
    s = s.replace("\u2212", "-").replace("\u2013", "-").replace("\u2014", "-")
    s = s.replace(" ", "")

    is_negative = False
    if s.startswith("(") and s.endswith(")"):
        is_negative = True
        s = s[1:-1].strip()

    if s.startswith("-"):
        is_negative = True
        s = s[1:].strip()
    elif s.startswith("+"):
        s = s[1:].strip()

    if not s:
        return None

    try:
        val = float(s)
    except ValueError:
        return None

    return -val if is_negative else val


def _is_bare_year(raw: str, value: Optional[float]) -> bool:
    """True for tokens such as '2023' that are years, not financial values."""
    if value is None or not float(value).is_integer():
        return False
    if not (_MIN_YEAR <= value <= _MAX_YEAR):
        return False
    return not any(ch in raw for ch in "$,\u20ac\u00a3\u00a5.()-\u2212")


def _iter_number_tokens(text: str):
    for match in NUMBER_TOKEN_RE.finditer(text):
        raw = match.group("token").strip()
        if not raw or not any(ch.isdigit() for ch in raw):
            continue
        yield raw, match.start(), match.end()


def _token_score(raw: str, start: int, match_end: int) -> int:
    score = 0
    if any(symbol in raw for symbol in CURRENCY_SYMBOLS):
        score += 4
    if "," in raw:
        score += 2
    stripped = raw.strip()
    if stripped.startswith("(") and stripped.endswith(")"):
        score += 2
    if "." in raw:
        score += 1
    if re.search(r"[-\u2212]", raw):
        score += 1
    if start >= match_end:
        score += 1
    value = _parse_financial_number(raw)
    if _is_bare_year(raw, value):
        score -= 10
    return score


def _select_value_token(
    line: str, match_end: int
) -> Tuple[Optional[str], Optional[float]]:
    """
    Selects the most plausible financial value on a line.

    Currency-marked values, values with thousands separators, and values that
    follow the metric label are preferred. Bare years (for example a fiscal
    year printed before the amount) are ignored when possible.
    """
    candidates = []
    for raw, start, _end in _iter_number_tokens(line):
        value = _parse_financial_number(raw)
        if value is None:
            continue
        if _is_bare_year(raw, value):
            continue
        score = _token_score(raw, start, match_end)
        candidates.append((score, -start, raw, value))

    if not candidates:
        return None, None

    candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
    _score, _neg_start, raw, value = candidates[0]
    return raw, value


def _detect_currency(text: str) -> str:
    for symbol, code in CURRENCY_SYMBOLS.items():
        if symbol in text:
            return code
    lowered = text.lower()
    if "euros" in lowered or "euro" in lowered:
        return "EUR"
    if "pounds" in lowered or "sterling" in lowered:
        return "GBP"
    if "yen" in lowered:
        return "JPY"
    return "USD"


def _detect_scale(text: str, default: Optional[float] = None) -> Optional[float]:
    """Detects an explicit 'in thousands/millions/billions' scale statement."""
    counts: Dict[float, int] = {}
    for pattern, scale in SCALE_PATTERNS:
        found = len(pattern.findall(text))
        if found:
            counts[scale] = counts.get(scale, 0) + found

    if not counts:
        return default
    return max(counts, key=counts.get)


def _detect_period(text: str, default_year: Optional[int] = None) -> Optional[str]:
    for pattern in PERIOD_PATTERNS:
        match = pattern.search(text)
        if not match:
            continue
        value = match.group(1).strip()
        if value.isdigit():
            return f"FY{value}"
        return value
    return f"FY{default_year}" if default_year else None


def _apply_scale(
    metric_name: str,
    value: float,
    scale: Optional[float],
    default_multiplier: float,
) -> float:
    """
    Applies the detected statement scale to a monetary value.

    EPS is a per-share amount and is never multiplied by thousands/millions.
    When no explicit scale is present, values below one million are treated as
    being expressed in millions (the convention used by the original parser);
    values that already look absolute are left alone.
    """
    if metric_name == "Diluted EPS":
        return value

    if scale is not None:
        return value * scale

    if abs(value) < 1_000_000:
        return value * default_multiplier

    return value


def _candidate_confidence(line: str, full_text: str) -> float:
    """
    Deterministic extraction-confidence heuristic.

    This is **not** a trained probability, a financial-correctness score, or an
    SEC-accuracy measure. It starts from a fixed parsing prior (0.88) and only
    adjusts for document signals that make a line more or less likely to be a
    genuine financial-statement line:

    * +0.04 when the line carries a currency symbol,
    * +0.02 when the document is a consolidated statement,
    * -0.12 when the line is marked unaudited,
    * -0.12 when the line is marked estimated or comes from a footnote.

    The result is clamped to 0.50..0.99. A value such as 0.92 therefore means
    "the parser found a strong statement line", not "the number is 92%
    financially correct".
    """
    confidence = 0.88
    if any(symbol in line for symbol in CURRENCY_SYMBOLS):
        confidence += 0.04
    if "consolidated" in full_text.lower():
        confidence += 0.02
    lowered = line.lower()
    if "unaudited" in lowered:
        confidence -= 0.12
    if "estimated" in lowered or "footnote" in lowered:
        confidence -= 0.12
    return round(min(0.99, max(0.50, confidence)), 2)


def _candidate_score(
    pattern_index: int,
    line: str,
    raw_value: str,
    page_number: int,
    line_number: int,
) -> float:
    score = float(max(0, 4 - pattern_index))
    lowered = line.lower()
    if "consolidated" in lowered:
        score += 3.0
    if any(symbol in line for symbol in CURRENCY_SYMBOLS):
        score += 2.0
    if "," in raw_value:
        score += 1.0
    if "statement" in lowered:
        score += 1.0
    # Prefer earlier pages/lines when everything else is equal.
    score -= page_number * 0.001
    score -= line_number * 0.0001
    return score


def _extract_metrics_from_pages(
    pages: List[Dict[str, Any]],
    default_multiplier: float = DEFAULT_SCALE,
    fiscal_year: Optional[int] = None,
) -> List[Dict[str, Any]]:
    full_text = "\n".join((page.get("text") or "") for page in pages)
    document_scale = _detect_scale(full_text)
    currency = _detect_currency(full_text)
    document_period = _detect_period(full_text, fiscal_year)

    candidates: Dict[str, List[Dict[str, Any]]] = {}

    for page_info in pages:
        page_number = page_info["page"]
        text = page_info["text"] or ""
        for line_number, line in enumerate(text.split("\n")):
            if not line.strip():
                continue
            line_lower = line.lower()

            for metric_name, patterns in METRIC_PATTERNS.items():
                matched = False
                for pattern_index, pattern in enumerate(patterns):
                    match = re.search(pattern, line_lower)
                    if not match:
                        continue

                    raw_value, parsed_value = _select_value_token(line, match.end())
                    if parsed_value is None:
                        continue

                    line_scale = _detect_scale(line, document_scale)
                    final_value = _apply_scale(
                        metric_name,
                        parsed_value,
                        line_scale,
                        default_multiplier,
                    )

                    # Reject implausible magnitudes (for example a page number
                    # picked up from a table of contents) rather than inventing
                    # a value. EPS is allowed to be small.
                    if metric_name == "Diluted EPS":
                        if abs(final_value) > 10_000:
                            continue
                        unit = f"{currency}/share"
                    else:
                        if abs(final_value) < 1_000:
                            continue
                        unit = currency

                    period = _detect_period(line, None) or document_period

                    candidate = {
                        "name": metric_name,
                        "value": final_value,
                        "unit": unit,
                        "period": period,
                        "confidence_score": _candidate_confidence(line, full_text),
                        "source_snippet": f"Page {page_number}: {line.strip()}",
                    }
                    candidate["_score"] = _candidate_score(
                        pattern_index,
                        line,
                        raw_value,
                        page_number,
                        line_number,
                    )
                    candidates.setdefault(metric_name, []).append(candidate)
                    matched = True
                    break

                if matched:
                    continue

    extracted_metrics: List[Dict[str, Any]] = []
    for metric_name in METRIC_PATTERNS:
        metric_candidates = candidates.get(metric_name)
        if not metric_candidates:
            continue
        best = max(metric_candidates, key=lambda item: item["_score"])
        best.pop("_score", None)
        extracted_metrics.append(best)

    return extracted_metrics


def extract_document(
    file_path: str,
    default_multiplier: float = DEFAULT_SCALE,
    fiscal_year: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Extracts text, page count, preview, and supported metrics from a PDF.

    Raises ``ValueError`` for corrupt/encrypted documents and for documents
    without extractable text (typically scanned/image-only PDFs). OCR is not
    implemented, so such files are reported explicitly rather than guessed.
    """
    doc_data = extract_text_and_tables_from_pdf(file_path)
    pages = doc_data["pages"]
    full_text = "\n".join((page.get("text") or "") for page in pages)

    if not full_text.strip():
        raise ValueError(
            "No extractable text was found in this PDF. It may be a scanned or "
            "image-only document; OCR is not implemented, so this filing cannot "
            "be processed. Please upload a text-based PDF."
        )

    metrics = _extract_metrics_from_pages(
        pages,
        default_multiplier=default_multiplier,
        fiscal_year=fiscal_year,
    )

    return {
        "metrics": metrics,
        "page_count": len(pages),
        "text_preview": full_text.strip()[:2000],
        "character_count": len(full_text),
        "identity": extract_document_identity(full_text, metrics),
    }


def extract_metrics_from_document(
    file_path: str,
    default_multiplier: float = DEFAULT_SCALE,
    fiscal_year: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """
    Extracts supported financial metrics from an uploaded 10-K / 10-Q PDF.

    Only metrics found in the document are returned. The caller is responsible
    for treating an empty list as "nothing extractable" rather than inventing
    values.
    """
    return extract_document(
        file_path,
        default_multiplier=default_multiplier,
        fiscal_year=fiscal_year,
    )["metrics"]
