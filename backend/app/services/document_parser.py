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
            r"(?:\b(?:in|amounts\s+in|dollars\s+in|figures\s+in|expressed\s+in|"
            r"presented\s+in)\s+billions?\b|"
            r"\(\s*(?:in\s+)?billions?\s*\)|"
            r"\b(?:USD|EUR|GBP|JPY|CAD|AUD|CHF|CNY|INR)\s+billions?\b|"
            r"\bbillions?\s+of\s+(?:USD|dollars?|euros?|pounds?)\b)",
            re.IGNORECASE,
        ),
        1_000_000_000.0,
    ),
    (
        re.compile(
            r"(?:\b(?:in|amounts\s+in|dollars\s+in|figures\s+in|expressed\s+in|"
            r"presented\s+in)\s+millions?\b|"
            r"\(\s*(?:in\s+)?millions?\s*\)|"
            r"\b(?:USD|EUR|GBP|JPY|CAD|AUD|CHF|CNY|INR)\s+millions?\b|"
            r"\bmillions?\s+of\s+(?:USD|dollars?|euros?|pounds?)\b)",
            re.IGNORECASE,
        ),
        1_000_000.0,
    ),
    (
        re.compile(
            r"(?:\b(?:in|amounts\s+in|dollars\s+in|figures\s+in|expressed\s+in|"
            r"presented\s+in)\s+thousands?\b|"
            r"\(\s*(?:in\s+)?thousands?\s*\)|"
            r"\b(?:USD|EUR|GBP|JPY|CAD|AUD|CHF|CNY|INR)\s+thousands?\b|"
            r"\bthousands?\s+of\s+(?:USD|dollars?|euros?|pounds?)\b)",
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
# Every metric maps to one or more official US-GAAP concepts in
# ``xbrl_service.CONCEPT_MAP``.
METRIC_PATTERNS: Dict[str, List[str]] = {
    # --- Income statement -------------------------------------------------
    "Total Revenue": [
        r"\btotal\s+(?:net\s+)?(?:sales|revenues?)\b",
        r"\bnet\s+(?:sales|revenues?)\b",
        r"^\s*(?:sales|revenues?)\b",
        r"\brevenues?\s+from\s+operations\b",
    ],
    "Cost of Revenue": [
        r"\btotal\s+cost\s+of\s+(?:revenues?|sales|goods\s+and\s+services\s+sold)\b",
        r"\bcost\s+of\s+(?:revenues?|sales|goods\s+sold|products?\s+sold|services)\b",
        r"\bcost\s+of\s+goods\s+and\s+services\s+sold\b",
    ],
    "Gross Profit": [
        r"\bgross\s+(?:profit|margin)\b",
    ],
    "Research and Development": [
        r"\bresearch\s+and\s+development(?:\s+expenses?)?\b",
        r"\br\s*&\s*d\s+expenses?\b",
    ],
    "Selling General and Administrative": [
        r"\b(?:selling|sales),?\s+general,?\s+(?:and\s+)?administrative(?:\s+expenses?)?\b",
        r"\b(?:selling|sales),?\s+general\s+and\s+administrative\b",
        r"\bsg\s*&\s*a(?:\s+expenses?)?\b",
        r"\bgeneral\s+and\s+administrative\s+expenses?\b",
    ],
    "Selling and Marketing": [
        r"\bselling\s+and\s+marketing(?:\s+expenses?)?\b",
        r"\bsales\s+and\s+marketing(?:\s+expenses?)?\b",
    ],
    "Operating Expenses": [
        r"\btotal\s+operating\s+expenses?\b",
        r"\boperating\s+expenses?\b",
    ],
    "Operating Income": [
        r"\boperating\s+(?:income|profit|loss)\b",
        r"\bincome\s+from\s+operations\b",
    ],
    "Interest Expense": [
        r"\binterest\s+expense(?:\s*(?:,|-|\u2013|\u2014)?\s*net)?\b",
        r"\binterest\s+and\s+debt\s+expense\b",
    ],
    "Income Before Tax": [
        r"\b(?:income|earnings)\s+(?:\(loss\)\s+)?before\s+"
        r"(?:provision\s+for\s+)?income\s+tax(?:es)?\b",
        r"\bpre[-\s]?tax\s+(?:income|earnings|profit)\b",
        r"\bincome\s+before\s+tax\b",
    ],
    "Income Tax Expense": [
        r"\b(?:provision\s+for|benefit\s+from|expense\s+for)\s+income\s+tax(?:es)?\b",
        r"\bprovision\s+for\s*\(?\s*benefit\s+from\s*\)?\s+income\s+tax(?:es)?\b",
        r"\bincome\s+tax\s+(?:expense|provision|benefit)\b",
        r"^\s*income\s+tax(?:es)?\b",
    ],
    "Net Income": [
        r"\bnet\s+(?:income|loss|earnings)\b"
        r"(?!\s+(?:per\s+share|before|prior\s+to))"
        r"(?!.*\battributable\b)",
        r"\bnet\s+income\s+attributable\s+to\b",
    ],
    "Basic EPS": [
        r"\bbasic\s+(?:net\s+income\s+per\s+share|"
        r"earnings\s+per\s+(?:common\s+)?share|eps|per\s+share)\b",
        r"\b(?:net\s+income\s+per\s+share|earnings\s+per\s+(?:common\s+)?share)"
        r"\s*[-\u2013\u2014:]\s*basic\b",
        r"\bper\s+share\s*[-\u2013\u2014:]\s*basic\b",
    ],
    "Diluted EPS": [
        r"\b(?:diluted\s+)?(?:net\s+income\s+per\s+share|"
        r"earnings\s+per\s+(?:common\s+)?share)\s*[-\u2013\u2014:]\s*diluted\b",
        r"\bdiluted\s+(?:earnings\s+per\s+share|eps|per\s+share)\b",
        r"\bper\s+share\s*[-\u2013\u2014:]\s*diluted\b",
    ],
    # --- Balance sheet ----------------------------------------------------
    "Cash and Cash Equivalents": [
        r"\bcash\s+and\s+cash\s+equivalents\b",
        r"\bcash\s+and\s+equivalents\b",
    ],
    "Accounts Receivable": [
        r"\b(?:accounts|trade)\s+receivables?(?:,?\s+net)?\b",
        r"\breceivables,?\s+net\b",
    ],
    "Inventory": [
        r"\b(?:total\s+)?inventor(?:y|ies)(?:,?\s+net)?\b",
    ],
    "Total Current Assets": [
        r"\btotal\s+current\s+assets\b",
    ],
    "Property Plant and Equipment": [
        r"\bproperty,?\s+plant,?\s+(?:and\s+)?equipment(?:,?\s+net)?\b",
        r"\bproperty\s+and\s+equipment(?:,?\s+net)?\b",
    ],
    "Goodwill": [
        r"^\s*goodwill\b",
        r"\bgoodwill\s*,?\s*net\b",
    ],
    "Total Assets": [
        r"\btotal\s+assets\b",
    ],
    "Accounts Payable": [
        r"\baccounts\s+payable\b",
        r"\btrade\s+payables?\b",
    ],
    "Total Current Liabilities": [
        r"\btotal\s+current\s+liabilities\b",
    ],
    "Long-Term Debt": [
        r"\blong[-\s]term\s+debt(?:,?\s+(?:net|non-?current))?\b",
        r"\blong[-\s]term\s+borrowings?\b",
        r"\bnon-?current\s+(?:portion\s+of\s+)?long[-\s]term\s+debt\b",
        r"^\s*term\s+debt\b",
        r"\bdebt\s+and\s+finance\s+leases,?\s+net\s+of\s+current\s+portion\b",
    ],
    "Total Liabilities": [
        r"\btotal\s+liabilities\b(?!\s+and\s+equity)",
    ],
    "Retained Earnings": [
        r"\bretained\s+earnings\b",
        r"\baccumulated\s+deficit\b",
    ],
    "Shareholders' Equity": [
        r"\btotal\s+(?:stockholders'?|shareholders'?)\s+equity\b",
        r"\btotal\s+equity\b",
        r"\b(?:stockholders'?|shareholders'?)\s+equity\b",
    ],
    # --- Cash-flow statement ---------------------------------------------
    "Operating Cash Flow": [
        r"\bcash\s+(?:provided\s+by|generated\s+by|from|used\s+in)\s+"
        r"operating\s+activities\b",
        r"\bnet\s+cash\s+(?:provided\s+by|from|used\s+in)\s+"
        r"(?:operating\s+activities|operations?)\b",
        r"\bnet\s+cash\s+from\s+operations\b",
        r"\boperating\s+cash\s+flows?\b",
    ],
    "Depreciation and Amortization": [
        r"\bdepreciation,?\s*(?:and\s+|&\s+)?amortization\b",
        r"\bdepreciation,?\s+depletion\s+and\s+amortization\b",
    ],
    "Investing Cash Flow": [
        r"\bnet\s+cash\s+(?:provided\s+by|used\s+in|from)\s+investing"
        r"(?:\s+activities)?\b",
        r"\bcash\s+(?:generated\s+by|provided\s+by|used\s+in|from)\s*"
        r"(?:/\s*\([^)]*\))?\s*investing\s+activities\b",
        r"\bcash\s+flows?\s+(?:from|used\s+in|provided\s+by)\s+investing\s+activities\b",
    ],
    "Capital Expenditure": [
        r"\bcapital\s+expenditures?\b",
        r"\b(?:purchases?|additions?|acquisitions?)\s+(?:of|to)\s+property,?\s+"
        r"(?:plant,?\s+)?(?:and\s+)?equipment\b",
        r"\bpurchases?\s+related\s+to\s+property\s+and\s+equipment"
        r"(?:\s+and\s+intangible\s+assets)?\b",
        r"\bpayments?\s+(?:for\s+acquisition\s+of|to\s+acquire|for)\s+"
        r"property,?\s+(?:plant,?\s+)?(?:and\s+)?equipment\b",
    ],
    "Financing Cash Flow": [
        r"\bnet\s+cash\s+(?:provided\s+by|used\s+in|from)\s+financing"
        r"(?:\s+activities)?\b",
        r"\bcash\s+(?:generated\s+by|provided\s+by|used\s+in|from)\s*"
        r"(?:/\s*\([^)]*\))?\s*financing\s+activities\b",
        r"\bcash\s+flows?\s+(?:from|used\s+in|provided\s+by)\s+financing\s+activities\b",
    ],
    "Dividends Paid": [
        r"\b(?:common\s+stock\s+)?(?:cash\s+)?dividends?(?:\s+and\s+dividend\s+equivalents)?\s+paid\b",
        r"\bpayments?\s+(?:of|for)\s+dividends?(?:\s+and\s+dividend\s+equivalents)?\b",
        r"\bdividends?\s+paid\b",
    ],
    "Share Repurchases": [
        r"\bshare\s+repurchases?\b",
        r"\brepurchases?\s+of\s+(?:common\s+)?(?:stock|shares)\b",
        r"\b(?:common\s+)?stock\s+repurchased\b",
        r"\bpayments?\s+(?:for|related\s+to)\s+repurchases?\s+of\s+"
        r"(?:common\s+)?(?:stock|shares)\b",
    ],
    "Net Change in Cash": [
        r"\bnet\s+(?:increase|decrease|change)\s+in\s+cash"
        r"(?:\s+and\s+cash\s+equivalents)?\b",
        r"\b(?:net\s+)?(?:increase|decrease|change)\s*"
        r"(?:\([^)]*\)|/\s*\([^)]*\))?\s+in\s+cash\b",
    ],
    "Free Cash Flow": [
        r"\bfree\s+cash\s+flow\b",
    ],
}

#: Metrics whose SEC concepts are positive cash outflows while a PDF may show
#: them in accounting parentheses (negative). Comparison normalises the sign.
SIGN_NORMALISED_METRICS = {
    "Capital Expenditure",
    "Dividends Paid",
    "Share Repurchases",
}

#: Lines that start with "Current portion" are short-term debt, not the
#: Long-Term Debt balance.
CURRENT_PORTION_DEBT_RE = re.compile(
    r"\bcurrent\s+(?:portion|maturities)\s+of\s+long[-\s]term\s+debt\b",
    re.IGNORECASE,
)

#: "Accounts receivable, net" vs a footnote/ratio label.
_LINE_EXCLUDE_GUARDS: Dict[str, re.Pattern] = {
    "Accounts Receivable": re.compile(
        r"\b(?:turnover|days?|ratio|write-?off|non-?trade)\b", re.IGNORECASE
    ),
    "Inventory": re.compile(
        r"\b(?:turnover|days?|ratio|write-?down|reserve)\b", re.IGNORECASE
    ),
    "Goodwill": re.compile(
        r"\b(?:impairment|goodwill\s+and\s+intangible)\b", re.IGNORECASE
    ),
    "Interest Expense": re.compile(
        r"\b(?:interest\s+income|interest\s+and\s+other\s+income)\b", re.IGNORECASE
    ),
    "Income Tax Expense": re.compile(
        r"\b(?:before\s+(?:provision\s+for\s+)?income\s+taxes?|pre-?tax\s+income)\b",
        re.IGNORECASE,
    ),
    "Capital Expenditure": re.compile(
        r"\b(?:included\s+in\s+liabilities|non-?cash|supplemental)\b",
        re.IGNORECASE,
    ),
}

#: A combined "total liabilities and shareholders' equity" line is a balance
#: sheet total, not the Total Liabilities or Shareholders' Equity line.
COMBINED_LIABILITIES_EQUITY_RE = re.compile(
    r"\bliabilit(?:y|ies)\s*(?:and|&)\s*(?:total\s+)?"
    r"(?:(?:shareholders'?|stockholders'?)\s+)?equity\b"
    r"|\btotal\s+liabilities\s+and\s+equity\b",
    re.IGNORECASE,
)

#: Management-discussion prose that mentions a metric in passing. Such a line
#: is a weaker source than the statement line itself.
NARRATIVE_CUE_RE = re.compile(
    r"(?:\bincreased\b|\bdecreased\b|\bgrew\b|\bdeclined\b|\bcompared\s+(?:with|to)\b"
    r"|\bpercent\b|\bper\s?cent\b|%)",
    re.IGNORECASE,
)

#: Magnitude word printed directly after a number, e.g. ``$383.3 billion``.
INLINE_MAGNITUDE_RE = re.compile(
    r"^\s*(billion|million|thousand)s?\b", re.IGNORECASE
)
INLINE_MAGNITUDE_MULTIPLIERS = {
    "billion": 1_000_000_000.0,
    "million": 1_000_000.0,
    "thousand": 1_000.0,
}

#: "except number of shares which are reflected in thousands" describes share
#: counts, not the currency amounts, so it must not set the statement scale.
_SHARE_COUNT_SCALE_CONTEXT_RE = re.compile(
    r"(?:number\s+of\s+shares?|shares?\s+(?:are\s+|which\s+are\s+)?"
    r"(?:reflected|shown|stated)|share\s+(?:counts?|amounts?)|per\s+share)"
    r"[^.;]{0,80}$",
    re.IGNORECASE,
)

#: Cash-flow movement rows ("at beginning of year", "at end of year") are not
#: the balance-sheet Cash and Cash Equivalents line.
CASH_MOVEMENT_RE = re.compile(
    r"\b(?:at\s+)?(?:the\s+)?(?:beginning|end)\s+of\s+(?:the\s+)?(?:year|period|quarter)\b",
    re.IGNORECASE,
)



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
) -> Tuple[Optional[str], Optional[float], Optional[int]]:
    """
    Selects the most plausible financial value on a line.

    Currency-marked values, values with thousands separators, and values that
    follow the metric label are preferred. Bare years (for example a fiscal
    year printed before the amount) are ignored when possible.

    Returns ``(raw_token, value, token_end_offset)`` so the caller can inspect
    the text immediately after the number (for example ``$383.3 billion``).
    """
    candidates = []
    for raw, start, end in _iter_number_tokens(line):
        value = _parse_financial_number(raw)
        if value is None:
            continue
        if _is_bare_year(raw, value):
            continue
        score = _token_score(raw, start, match_end)
        candidates.append((score, -start, raw, value, end))

    if not candidates:
        return None, None, None

    candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
    _score, _neg_start, raw, value, end = candidates[0]
    return raw, value, end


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
        for match in pattern.finditer(text):
            prefix = text[max(0, match.start() - 90):match.start()]
            if _SHARE_COUNT_SCALE_CONTEXT_RE.search(prefix):
                continue
            counts[scale] = counts.get(scale, 0) + 1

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


EPS_METRICS = {"Basic EPS", "Diluted EPS"}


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
    if metric_name in EPS_METRICS:
        return value

    if scale is not None:
        return value * scale

    if abs(value) < 1_000_000:
        return value * default_multiplier

    return value


def _candidate_confidence(
    line: str,
    raw_value: Optional[str],
    pattern_index: int,
    *,
    on_statement_page: bool = False,
    column_aligned: bool = False,
    wrapped_continuation: bool = False,
) -> float:
    """
    Deterministic, evidence-based extraction-confidence heuristic.

    This is **not** a trained probability, a financial-correctness score, or an
    SEC-accuracy measure. Every metric is scored from the evidence found for
    that specific extraction, rather than from a single document-wide constant:

    * ``0.80`` base for a matched label with a parsed numeric value;
    * ``+0.06`` when the line sits on the matching consolidated statement page;
    * ``+0.04`` when the line has an explicit label/value delimiter (``:``),
      which makes simple single-line filings unambiguous;
    * ``+0.04`` when the value was selected from the reporting-year column of a
      detected multi-year column header;
    * ``+0.04`` when the selected numeric token itself carries a currency
      symbol (not merely elsewhere on the line);
    * ``+0.02`` when the selected token uses a thousands separator;
    * ``+0.02`` for the primary metric label pattern, ``+0.01`` for a secondary
      alias;
    * ``-0.03`` when the value had to be read from the following line;
    * ``-0.10`` for narrative/percentage commentary instead of a statement line;
    * ``-0.12`` when the line is marked unaudited, estimated, or footnote;
    * ``-0.02`` when the numeric token carries layout spacing noise such as a
      space before the closing parenthesis.

    The result is clamped to 0.50..0.99. Identical evidence produces identical
    scores; a metric cannot inherit a score from another document's metrics or
    from SEC reconciliation accuracy. A value such as 0.92 therefore means
    "the parser found a strong statement line with clear numeric formatting",
    not "the number is 92% financially correct".
    """
    confidence = 0.80
    if on_statement_page:
        confidence += 0.06
    if re.search(r":\s*(?:[\$\u20ac\u00a3\u00a5(+\-\u2212]|\d)", line):
        confidence += 0.04
    if column_aligned:
        confidence += 0.04

    token = (raw_value or "").strip()
    if any(symbol in token for symbol in CURRENCY_SYMBOLS):
        confidence += 0.04
    if "," in token:
        confidence += 0.02
    if pattern_index == 0:
        confidence += 0.02
    elif pattern_index == 1:
        confidence += 0.01

    if wrapped_continuation:
        confidence -= 0.03
    if re.search(r"\(\s|\s+\)", token):
        confidence -= 0.02

    lowered = line.lower()
    if NARRATIVE_CUE_RE.search(line):
        confidence -= 0.10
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
    metric_name: str = "",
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
    # A net-income line split out for noncontrolling interests is not the
    # consolidated net income line; the total line is preferred.
    if metric_name == "Net Income" and re.search(
        r"\battributable\b", lowered
    ):
        score -= 6.0
    # Narrative commentary ("revenue increased 8% to ...") is a weaker source
    # than the statement line itself.
    if NARRATIVE_CUE_RE.search(line):
        score -= 5.0
    # Cash-flow movement rows are not the balance-sheet cash line.
    if metric_name == "Cash and Cash Equivalents" and CASH_MOVEMENT_RE.search(line):
        score -= 4.0
    # Prefer earlier pages/lines when everything else is equal.
    score -= page_number * 0.001
    score -= line_number * 0.0001
    return score


_BARE_DILUTED_ROW_RE = re.compile(r"^diluted\b(?!.*\bshares?\b)", re.IGNORECASE)
_BARE_BASIC_ROW_RE = re.compile(r"^basic\b(?!.*\bshares?\b)", re.IGNORECASE)
_EPS_HEADER_RE = re.compile(
    r"(?:earnings\s+per\s+(?:common\s+)?share|"
    r"net\s+income(?:\s*\(loss\))?\s+per\s+share(?:\s+of\s+common\s+stock.*)?|"
    r"per\s+share(?:\s+of\s+common\s+stock.*)?)\s*:?\s*$",
    re.IGNORECASE,
)

#: Statement-page headings. A filing's consolidated statements are the
#: authoritative source for reported values; MD&A, segment tables, footnotes
#: and exhibits mention the same labels with different numbers.
STATEMENT_HEADING_PATTERNS: Dict[str, re.Pattern] = {
    "income": re.compile(
        r"^\s*(?:consolidated\s+)?(?:"
        r"statements?\s+of\s+(?:operations|income|earnings)|"
        r"income\s+statements?)\s*(?:\(continued\))?\s*:?\s*$",
        re.IGNORECASE | re.MULTILINE,
    ),
    "balance": re.compile(
        r"^\s*(?:consolidated\s+)?balance\s+sheets?"
        r"\s*(?:\(continued\))?\s*:?\s*$",
        re.IGNORECASE | re.MULTILINE,
    ),
    "cashflow": re.compile(
        r"^\s*(?:consolidated\s+)?(?:"
        r"statements?\s+of\s+cash\s+flows?|cash\s+flows?\s+statements?)"
        r"\s*(?:\(continued\))?\s*:?\s*$",
        re.IGNORECASE | re.MULTILINE,
    ),
}

METRIC_STATEMENT_KIND: Dict[str, str] = {
    # Income statement
    "Total Revenue": "income",
    "Cost of Revenue": "income",
    "Gross Profit": "income",
    "Research and Development": "income",
    "Selling General and Administrative": "income",
    "Selling and Marketing": "income",
    "Operating Expenses": "income",
    "Operating Income": "income",
    "Interest Expense": "income",
    "Income Before Tax": "income",
    "Income Tax Expense": "income",
    "Net Income": "income",
    "Basic EPS": "income",
    "Diluted EPS": "income",
    # Balance sheet
    "Cash and Cash Equivalents": "balance",
    "Accounts Receivable": "balance",
    "Inventory": "balance",
    "Total Current Assets": "balance",
    "Property Plant and Equipment": "balance",
    "Goodwill": "balance",
    "Total Assets": "balance",
    "Accounts Payable": "balance",
    "Total Current Liabilities": "balance",
    "Long-Term Debt": "balance",
    "Total Liabilities": "balance",
    "Retained Earnings": "balance",
    "Shareholders' Equity": "balance",
    # Cash-flow statement
    "Operating Cash Flow": "cashflow",
    "Depreciation and Amortization": "cashflow",
    "Investing Cash Flow": "cashflow",
    "Capital Expenditure": "cashflow",
    "Financing Cash Flow": "cashflow",
    "Dividends Paid": "cashflow",
    "Share Repurchases": "cashflow",
    "Net Change in Cash": "cashflow",
    "Free Cash Flow": "cashflow",
}

_MATCH_TRANSLATION = str.maketrans(
    {
        "\u2019": "'",
        "\u2018": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u00a0": " ",
        "\u2013": "-",
        "\u2014": "-",
        "\u2212": "-",
    }
)


def _normalise_for_match(text: str) -> str:
    """Normalises typographic characters without changing string length."""
    return (text or "").translate(_MATCH_TRANSLATION)


_SECTION_HEADER_RE = re.compile(
    r"^\s*(non[-\s]?current|current|long[-\s]?term)\s+"
    r"(assets|liabilities)\b",
    re.IGNORECASE,
)
_NUMERIC_ONLY_LINE_RE = re.compile(r"^[\s$\u20ac\u00a3\u00a5()+\-\u2212\d,.]+$")
_COMBINED_GUARDED_METRICS = {"Total Liabilities", "Shareholders' Equity"}

_YEAR_TOKEN_RE = re.compile(r"\b(?:19|20)\d{2}\b")
_COLUMN_HEADER_EXCLUDE_RE = re.compile(
    r"\b(?:total|revenue|revenues|sales|income|assets|liabilities|equity|cash|"
    r"operating|gross|net|earnings|per\s+share|diluted|basic)\b",
    re.IGNORECASE,
)


def _header_column_years(line: str) -> Optional[List[int]]:
    """
    Returns the column years from a statement header such as
    ``Year Ended June 30, 2025 2024`` or ``2022 2023``.

    Only short header-like lines qualify, so narrative sentences that mention
    several years are not mistaken for column headers.
    """
    if len(line) > 140 or len(line.split()) > 12:
        return None
    if _COLUMN_HEADER_EXCLUDE_RE.search(line):
        return None
    years = [int(year) for year in _YEAR_TOKEN_RE.findall(line)]
    if len(years) < 2 or len(years) > 4:
        return None
    return years


def _select_column_token(
    line: str,
    match_end: int,
    column_count: int,
    target_index: int,
) -> Optional[Tuple[str, float, int]]:
    """
    Picks the value in the column whose header year is the reporting year.

    Labels sometimes carry their own numbers before the reported columns, for
    example "Property and equipment, net of accumulated depreciation of
    $118,691 and $93,653 313,076 204,966" or "shares authorized 24,000;
    outstanding 7,427 and 7,434 117,406 109,095". The rightmost
    ``column_count`` tokens are the statement columns in that layout.
    """
    tokens = []
    for raw, start, end in _iter_number_tokens(line):
        if start < match_end:
            continue
        value = _parse_financial_number(raw)
        if value is None or _is_bare_year(raw, value):
            continue
        tokens.append((raw, value, end))
    if len(tokens) < column_count or target_index >= column_count:
        return None
    column_tokens = tokens[-column_count:]
    return column_tokens[target_index]


def _looks_like_value_continuation(line: str) -> bool:
    """
    True when a non-empty line is a wrapped value row, either numeric-only or
    a short lowercase continuation such as "equivalents 371 5,991 (794)".
    """
    stripped = (line or "").strip()
    if not stripped or not any(ch.isdigit() for ch in stripped):
        return False
    if _NUMERIC_ONLY_LINE_RE.match(stripped):
        return True
    if not re.match(r"^[a-z]", stripped):
        return False
    parts = stripped.split()
    if len(parts) > 8:
        return False
    numeric_tokens = list(_iter_number_tokens(stripped))
    return bool(numeric_tokens) and len(numeric_tokens) * 2 >= len(parts)


def _extract_metrics_from_pages(
    pages: List[Dict[str, Any]],
    default_multiplier: float = DEFAULT_SCALE,
    fiscal_year: Optional[int] = None,
) -> List[Dict[str, Any]]:
    full_text = "\n".join((page.get("text") or "") for page in pages)
    document_scale = _detect_scale(full_text)
    currency = _detect_currency(full_text)
    document_period = _detect_period(full_text, fiscal_year)
    period_year_match = re.search(r"\b((?:19|20)\d{2})\b", document_period or "")
    reporting_year_int = (
        int(period_year_match.group(1)) if period_year_match else fiscal_year
    )

    # Classify pages that carry a consolidated financial statement heading.
    # When any statement page exists, metrics are read only from their matching
    # statement page; MD&A, footnotes, exhibits and segment tables can mention
    # the same labels with different (or percentage) numbers.
    page_statement_kinds: Dict[int, set] = {}
    for page_info in pages:
        page_text = _normalise_for_match(page_info.get("text") or "")
        kinds = set()
        for raw_line in page_text.splitlines():
            stripped = raw_line.strip()
            # A statement heading starts with a capital letter; wrapped prose
            # such as "within our consolidated balance sheets:" is a reference,
            # not a statement page heading.
            if not stripped or not stripped[0].isupper():
                continue
            for kind, pattern in STATEMENT_HEADING_PATTERNS.items():
                if pattern.match(stripped):
                    kinds.add(kind)
        page_statement_kinds[page_info["page"]] = kinds
    has_statement_pages = any(page_statement_kinds.values())

    candidates: Dict[str, List[Dict[str, Any]]] = {}

    for page_info in pages:
        page_number = page_info["page"]
        text = page_info["text"] or ""
        page_kinds = page_statement_kinds.get(page_number, set())
        lines = text.split("\n")
        recent_lines: List[str] = []
        column_years: Optional[List[int]] = None
        section: Optional[str] = None
        for line_number, line in enumerate(lines):
            if not line.strip():
                continue
            match_line = _normalise_for_match(line)
            line_lower = match_line.lower()

            section_match = _SECTION_HEADER_RE.match(match_line.strip())
            if section_match:
                section = re.sub(
                    r"\s+", "-", section_match.group(1).strip().lower()
                )

            header_years = _header_column_years(line)
            if header_years:
                column_years = header_years

            # A label with its value on the immediately following line (common
            # in extracted table cells) is still a valid statement line.
            next_line = ""
            for lookahead in range(line_number + 1, min(len(lines), line_number + 4)):
                if lines[lookahead].strip():
                    next_line = lines[lookahead].strip()
                    break
            next_line_is_continuation = bool(
                next_line and _looks_like_value_continuation(next_line)
            )

            # "Earnings per share:" followed by "Basic" and "Diluted" rows is a
            # common layout (Apple, many 10-Ks) where the single word identifies
            # the metric.
            eps_context_match = None
            if any(_EPS_HEADER_RE.search(prior) for prior in recent_lines[-3:]):
                eps_context_match = _BARE_DILUTED_ROW_RE.match(line_lower.strip())
            basic_eps_context_match = None
            if any(_EPS_HEADER_RE.search(prior) for prior in recent_lines[-3:]):
                basic_eps_context_match = _BARE_BASIC_ROW_RE.match(
                    line_lower.strip()
                )

            for metric_name, patterns in METRIC_PATTERNS.items():
                required_kind = METRIC_STATEMENT_KIND.get(metric_name)
                on_statement_page = bool(
                    required_kind is not None and required_kind in page_kinds
                )
                if has_statement_pages:
                    if not on_statement_page:
                        continue
                if (
                    metric_name in _COMBINED_GUARDED_METRICS
                    and COMBINED_LIABILITIES_EQUITY_RE.search(line_lower)
                ):
                    continue
                if metric_name == "Long-Term Debt" and CURRENT_PORTION_DEBT_RE.search(
                    line_lower
                ):
                    continue
                if (
                    metric_name == "Long-Term Debt"
                    and re.match(r"^\s*term\s+debt\b", line_lower)
                    and section == "current"
                ):
                    continue
                exclude_guard = _LINE_EXCLUDE_GUARDS.get(metric_name)
                if exclude_guard and exclude_guard.search(line_lower):
                    continue

                match_ends: List[Tuple[int, int]] = []
                if metric_name == "Diluted EPS" and eps_context_match is not None:
                    match_ends.append((0, eps_context_match.end()))
                if metric_name == "Basic EPS" and basic_eps_context_match is not None:
                    match_ends.append((0, basic_eps_context_match.end()))
                for pattern_index, pattern in enumerate(patterns):
                    match = re.search(pattern, line_lower)
                    if match:
                        match_ends.append((pattern_index, match.end()))
                if not match_ends:
                    continue

                matched = False
                for pattern_index, match_end in match_ends:
                    selected = None
                    column_aligned = False
                    if column_years and reporting_year_int in column_years:
                        selected = _select_column_token(
                            line,
                            match_end,
                            len(column_years),
                            column_years.index(reporting_year_int),
                        )
                        column_aligned = selected is not None
                    if selected is not None:
                        raw_value, parsed_value, token_end = selected
                    else:
                        raw_value, parsed_value, token_end = _select_value_token(
                            line, match_end
                        )
                    value_line = line
                    used_next_line = False
                    if parsed_value is None and next_line_is_continuation:
                        next_selected = None
                        if column_years and reporting_year_int in column_years:
                            next_selected = _select_column_token(
                                next_line,
                                0,
                                len(column_years),
                                column_years.index(reporting_year_int),
                            )
                        if next_selected is not None:
                            raw_value, parsed_value, token_end = next_selected
                            column_aligned = True
                        else:
                            raw_value, parsed_value, token_end = _select_value_token(
                                next_line, 0
                            )
                            column_aligned = False
                        value_line = next_line
                        used_next_line = True
                    if parsed_value is None:
                        continue

                    # A magnitude word directly after the number ("$383.3
                    # billion") overrides the document-level scale for that
                    # value.
                    inline_multiplier = None
                    if token_end is not None and metric_name not in EPS_METRICS:
                        tail_match = INLINE_MAGNITUDE_RE.match(value_line[token_end:])
                        if tail_match:
                            inline_multiplier = INLINE_MAGNITUDE_MULTIPLIERS[
                                tail_match.group(1).lower()
                            ]
                    if inline_multiplier is not None:
                        final_value = parsed_value * inline_multiplier
                    else:
                        line_scale = _detect_scale(value_line, document_scale)
                        final_value = _apply_scale(
                            metric_name,
                            parsed_value,
                            line_scale,
                            default_multiplier,
                        )

                    # Reject implausible magnitudes (for example a page number
                    # picked up from a table of contents) rather than inventing
                    # a value. EPS is allowed to be small; an explicit zero is a
                    # real reported value.
                    if metric_name in EPS_METRICS:
                        if abs(final_value) > 10_000:
                            continue
                        unit = f"{currency}/share"
                    else:
                        if final_value != 0 and abs(final_value) < 1_000:
                            continue
                        unit = currency

                    period = _detect_period(match_line, None) or document_period
                    snippet = line.strip()
                    if used_next_line:
                        snippet = f"{snippet} {value_line.strip()}"

                    candidate = {
                        "name": metric_name,
                        "value": final_value,
                        "unit": unit,
                        "period": period,
                        "confidence_score": _candidate_confidence(
                            match_line,
                            raw_value,
                            pattern_index,
                            on_statement_page=on_statement_page,
                            column_aligned=column_aligned,
                            wrapped_continuation=used_next_line,
                        ),
                        "source_snippet": f"Page {page_number}: {snippet}",
                    }
                    candidate["_score"] = _candidate_score(
                        pattern_index,
                        match_line,
                        raw_value,
                        page_number,
                        line_number,
                        metric_name=metric_name,
                    )
                    if used_next_line:
                        candidate["_score"] -= 1.0
                    candidates.setdefault(metric_name, []).append(candidate)
                    matched = True
                    break

                if matched:
                    continue

            recent_lines.append(match_line)
            if len(recent_lines) > 3:
                recent_lines.pop(0)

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
