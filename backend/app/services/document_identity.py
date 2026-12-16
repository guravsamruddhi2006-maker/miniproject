"""
Company and reporting identity extracted from an uploaded filing.

The PDF intake workflow must never inherit a company or fiscal year from the
ticker form. This module reads the document itself and returns only what the
document actually states:

* company name (heading),
* entity identifier (for example ``Entity ID: NSC-TEST-025``),
* SEC CIK and ticker when explicitly printed,
* reporting period end and reporting year,
* currency.

``build_reference`` then decides whether those facts are strong enough to run
SEC XBRL reconciliation. A company is only treated as a verified reference when
the document explicitly names a supported ticker/CIK or its company name matches
a known SEC filer exactly. Unknown or fictional companies resolve to
``comparison_allowed = False`` and no accuracy score is produced.

Nothing in this module invents a company, ticker, year, or currency. Missing
values stay ``None``.
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from app.services.xbrl_service import (
    CIK_MAPPING,
    COMPANY_NAMES,
    registrant_names_match,
    resolve_cik,
)

# ---------------------------------------------------------------------------
# Known SEC filers
# ---------------------------------------------------------------------------

#: Normalised company-name aliases for the tickers the application can verify.
#: Matching is exact after removing legal suffixes and punctuation, so a
#: fictional "Northstar Components Ltd." can never be mistaken for Apple.
COMPANY_NAME_ALIASES: Dict[str, str] = {
    "apple": "AAPL",
    "apple computer": "AAPL",
    "microsoft": "MSFT",
    "tesla": "TSLA",
    "nvidia": "NVDA",
    "alphabet": "GOOGL",
    "google": "GOOGL",
    "amazon": "AMZN",
    "amazon com": "AMZN",
    "meta": "META",
    "meta platforms": "META",
    "facebook": "META",
}

_CIK_TO_TICKER: Dict[str, str] = {
    cik: ticker for ticker, cik in CIK_MAPPING.items()
}

_LEGAL_SUFFIXES = {
    "inc",
    "incorporated",
    "corp",
    "corporation",
    "company",
    "co",
    "ltd",
    "limited",
    "plc",
    "llc",
    "llp",
    "lp",
    "group",
    "holdings",
    "holding",
    "sa",
    "ag",
    "nv",
    "se",
    "oy",
    "ab",
    "spa",
}

# ---------------------------------------------------------------------------
# Patterns
# ---------------------------------------------------------------------------

_COMPANY_SUFFIX_RE = re.compile(
    r"\b(?:inc|incorporated|corp|corporation|company|co|ltd|limited|plc|llc|"
    r"llp|lp|group|holdings|holding|sa|ag|nv|se|oy|ab|spa)\b\.?",
    re.IGNORECASE,
)

#: Lines that are labels or statement text, never a company heading.
_COMPANY_LINE_REJECT_RE = re.compile(
    r"\b(?:form\s+10-[kq]|annual\s+report|quarterly\s+report|"
    r"consolidated\s+(?:financial\s+)?statements?|financial\s+statements?|"
    r"statement\s+of|balance\s+sheet|income\s+statement|cash\s+flow|"
    r"notes\s+to|table\s+of\s+contents|amounts?\s+in|figures\s+in|"
    r"fiscal\s+year|year\s+ended|period\s+end(?:ed|ing)?|reporting\s+period|"
    r"currency|entity\s+(?:id|identifier)|company\s+(?:id|name)|"
    r"registrant\s+(?:id|name)|legal\s+(?:company\s+)?name|"
    r"ticker|trading\s+symbol|total\s+|net\s+|operating\s+|gross\s+|"
    r"cash\s+and)\b",
    re.IGNORECASE,
)

_COMPANY_NAME_LABEL_RE = re.compile(
    r"^\s*(?:legal\s+company\s+name|company\s+name|registrant\s+name|"
    r"legal\s+name|issuer\s+name|organization\s+name)\s*(?:[:\-]\s*)?(.+?)\s*$",
    re.IGNORECASE | re.MULTILINE,
)

_ENTITY_ID_RE = re.compile(
    r"\b(?:entity\s+(?:id|identifier)|company\s+(?:id|number)|"
    r"registrant\s+(?:id|number)|sec\s+registrant\s+number|"
    r"sec\s+file\s+number|file\s+number)\s*[:\-]\s*"
    r"([A-Za-z0-9][A-Za-z0-9._/\-]{1,40})",
    re.IGNORECASE,
)

_CIK_RE = re.compile(
    r"\b(?:central\s+index\s+key|sec\s+cik|cik)\s*"
    r"(?:no\.?|number|#)?\s*[:\-]?\s*(\d{1,10})\b",
    re.IGNORECASE,
)

_TICKER_RE = re.compile(
    r"\b(?:ticker(?:\s+symbol)?|trading\s+symbol|stock\s+symbol)\b"
    r"\s*[:\-]?\s*([A-Za-z]{1,5})\b",
    re.IGNORECASE,
)

_EXCHANGE_TICKER_RE = re.compile(
    r"\b(?:NASDAQ|NYSE(?:\s+American)?|AMEX|OTC)\s*[:\-]\s*"
    r"([A-Za-z]{1,5})\b",
    re.IGNORECASE,
)

_CURRENCY_CODE_RE = re.compile(
    r"\b(?:currency|reporting\s+currency|presentation\s+currency)\s*"
    r"[:\-]?\s*(USD|EUR|GBP|JPY|CAD|AUD|CHF|CNY|INR)\b",
    re.IGNORECASE,
)

#: A month-name date with an optional comma, e.g. ``June 30, 2025`` or
#: ``June 30 2025``. Group 1 is the whole date, group 2 the year.
_MONTH_DATE_BODY = r"([A-Za-z]{3,9}\s+\d{1,2},?\s+(\d{4}))"
_ISO_DATE_BODY = r"(\d{4}-\d{2}-\d{2})"

_PERIOD_END_PATTERNS = [
    re.compile(
        r"(?:fiscal\s+)?(?:year|period|quarter)\s+end(?:ed|ing)?\b\s*[:\-]?\s*"
        + _MONTH_DATE_BODY,
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:fiscal\s+)?(?:year|period|quarter)\s+end(?:ed|ing)?\b\s*[:\-]?\s*"
        + _ISO_DATE_BODY,
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:balance\s+sheet\s+date|as\s+of|dated)\b\s*[:\-]?\s*"
        + _MONTH_DATE_BODY,
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:balance\s+sheet\s+date|as\s+of|dated)\b\s*[:\-]?\s*"
        + _ISO_DATE_BODY,
        re.IGNORECASE,
    ),
    re.compile(
        r"\bended\s+" + _MONTH_DATE_BODY,
        re.IGNORECASE,
    ),
]

_MONTH_DATE_RE = re.compile(r"\b" + _MONTH_DATE_BODY + r"\b", re.IGNORECASE)
_ISO_DATE_RE = re.compile(r"\b" + _ISO_DATE_BODY + r"\b")

#: Explicit fiscal-year labels are evaluated before the period-end calendar
#: year, so a fiscal year ending in the following calendar year is not
#: mislabelled. ``year ended`` is a date, not a fiscal-year label.
_PERIOD_YEAR_PATTERNS = [
    re.compile(r"\bFY\s*['\"]?(\d{4})\b", re.IGNORECASE),
    re.compile(
        r"\bfiscal\s+(?:year|yr)\b\s*[:\-]?\s*(\d{4})\b",
        re.IGNORECASE,
    ),
    re.compile(r"\bfiscal\s+(\d{4})\b", re.IGNORECASE),
    re.compile(
        r"\b(?:annual\s+report(?:ing)?\s+(?:period|year)|reporting\s+year)\b"
        r"\s*[:\-]?\s*(\d{4})\b",
        re.IGNORECASE,
    ),
    re.compile(r"\bperiod\s*[:\-]?\s*(\d{4})\b", re.IGNORECASE),
]

_CURRENCY_SYMBOLS = {
    "$": "USD",
    "\u20ac": "EUR",
    "\u00a3": "GBP",
    "\u00a5": "JPY",
}

#: Explicit presentation-scale statements. The document's own wording is
#: preserved ("millions", "thousands", "billions"), never applied silently.
_SCALE_PATTERNS = [
    (
        re.compile(
            r"(?:\b(?:in|amounts\s+in|dollars\s+in|figures\s+in|"
            r"expressed\s+in|presented\s+in)\s+thousands?\b|"
            r"\(\s*(?:in\s+)?thousands?\s*\))",
            re.IGNORECASE,
        ),
        "thousands",
    ),
    (
        re.compile(
            r"(?:\b(?:in|amounts\s+in|dollars\s+in|figures\s+in|"
            r"expressed\s+in|presented\s+in)\s+millions?\b|"
            r"\(\s*(?:in\s+)?millions?\s*\))",
            re.IGNORECASE,
        ),
        "millions",
    ),
    (
        re.compile(
            r"(?:\b(?:in|amounts\s+in|dollars\s+in|figures\s+in|"
            r"expressed\s+in|presented\s+in)\s+billions?\b|"
            r"\(\s*(?:in\s+)?billions?\s*\))",
            re.IGNORECASE,
        ),
        "billions",
    ),
]


# ---------------------------------------------------------------------------
# Company name
# ---------------------------------------------------------------------------


def normalise_company_name(name: Optional[str]) -> Optional[str]:
    """Lower-cases a company name and drops punctuation/legal suffixes."""
    if not name:
        return None
    text = name.lower()
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    tokens = [token for token in text.split() if token]
    while tokens and tokens[-1] in _LEGAL_SUFFIXES:
        tokens.pop()
    normalised = " ".join(tokens).strip()
    return normalised or None


def match_company_to_ticker(name: Optional[str]) -> Optional[str]:
    """Returns a known ticker only for an exact normalised name match."""
    normalised = normalise_company_name(name)
    if not normalised:
        return None
    return COMPANY_NAME_ALIASES.get(normalised)


def _clean_company_candidate(candidate: str) -> str:
    """Trims a heading down to the registrant name, preserving its wording."""
    # "Microsoft Corporation (NASDAQ: MSFT)" -> "Microsoft Corporation"
    candidate = re.sub(r"\([^)]*\)", " ", candidate)
    # "Microsoft Corporation and subsidiaries" -> "Microsoft Corporation"
    candidate = re.split(
        r"\b(?:and|&)\s+(?:its\s+)?subsidiaries\b",
        candidate,
        flags=re.IGNORECASE,
    )[0]
    candidate = candidate.strip(" \t-–—:|,;")
    return re.sub(r"\s+", " ", candidate).strip()


def extract_company_name(text: str) -> Optional[str]:
    """Returns the first plausible company heading in the document text."""
    # An explicit label is the strongest signal and preserves the document's
    # own wording (e.g. "Legal company name Microsoft Corporation").
    labelled = _COMPANY_NAME_LABEL_RE.search(text or "")
    if labelled:
        candidate = _clean_company_candidate(labelled.group(1))
        if candidate and len(candidate) <= 120:
            return candidate

    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue

        # "Apple Inc. Form 10-K Annual Report" -> "Apple Inc."
        candidate = re.split(
            r"\b(?:form\s+10-[kq]|annual\s+report|quarterly\s+report)\b",
            line,
            flags=re.IGNORECASE,
        )[0]
        candidate = _clean_company_candidate(candidate)

        if not candidate or len(candidate) > 120:
            continue
        if _COMPANY_LINE_REJECT_RE.search(candidate):
            continue
        if _COMPANY_SUFFIX_RE.search(candidate):
            return candidate

        # A short, all-caps, multi-word heading is also a plausible company
        # name even without a legal suffix.
        words = candidate.split()
        if 2 <= len(words) <= 8 and candidate.isupper():
            return candidate

    return None


# ---------------------------------------------------------------------------
# Entity / CIK / ticker / currency
# ---------------------------------------------------------------------------


def extract_entity_id(text: str) -> Optional[str]:
    match = _ENTITY_ID_RE.search(text or "")
    if not match:
        return None
    value = match.group(1).strip().rstrip(".,;:")
    return value or None


def extract_cik(text: str) -> Optional[str]:
    match = _CIK_RE.search(text or "")
    if not match:
        return None
    return match.group(1).zfill(10)


def extract_ticker(text: str) -> Optional[str]:
    match = _TICKER_RE.search(text or "")
    if not match:
        match = _EXCHANGE_TICKER_RE.search(text or "")
    if not match:
        return None
    value = match.group(1).upper()
    # Labels such as "Ticker symbol" are consumed by the pattern, but guard
    # against common English words if a document uses the word "ticker"
    # without an actual symbol.
    if value in {"SYMBOL", "TICKER", "STOCK", "TRADING"}:
        return None
    return value


def extract_currency(text: str) -> Optional[str]:
    """Returns the explicitly stated currency, then a symbol/word fallback."""
    match = _CURRENCY_CODE_RE.search(text or "")
    if match:
        return match.group(1).upper()

    for symbol, code in _CURRENCY_SYMBOLS.items():
        if symbol in (text or ""):
            return code

    lowered = (text or "").lower()
    if "euros" in lowered or "euro" in lowered:
        return "EUR"
    if "pounds" in lowered or "sterling" in lowered:
        return "GBP"
    if "yen" in lowered:
        return "JPY"
    if "dollars" in lowered or "usd" in lowered:
        return "USD"
    return None


def extract_scale(text: str) -> Optional[str]:
    """
    Returns the presentation scale explicitly printed in the document.

    The value is descriptive only ("thousands", "millions", "billions"); the
    parser applies the numeric multiplier separately. When the document states
    no scale, ``None`` is returned rather than assuming one.
    """
    counts: Dict[str, int] = {}
    for pattern, label in _SCALE_PATTERNS:
        found = len(pattern.findall(text or ""))
        if found:
            counts[label] = counts.get(label, 0) + found
    if not counts:
        return None
    return max(counts, key=counts.get)


# ---------------------------------------------------------------------------
# Reporting period
# ---------------------------------------------------------------------------


def _parse_month_date(raw: str) -> Optional[str]:
    cleaned = re.sub(r"\s+", " ", raw.strip()).title()
    for fmt in ("%B %d, %Y", "%b %d, %Y"):
        try:
            return datetime.strptime(cleaned, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def extract_period_end(text: str) -> Tuple[Optional[str], Optional[str]]:
    """Returns ``(raw_date, iso_date)`` for the reporting period end."""
    for pattern in _PERIOD_END_PATTERNS:
        match = pattern.search(text or "")
        if match:
            raw = match.group(1).strip()
            return raw, _parse_month_date(raw)

    # Fall back to a single unambiguous date in the document.
    dates = _MONTH_DATE_RE.findall(text or "")
    distinct = {raw.strip() for raw, _year in dates}
    if len(distinct) == 1:
        raw = distinct.pop()
        return raw, _parse_month_date(raw)
    return None, None


def year_from_period(value: Optional[str]) -> Optional[int]:
    """Extracts a four-digit year from a period label or date."""
    if not value:
        return None
    text = str(value)

    for pattern in _PERIOD_END_PATTERNS:
        match = pattern.search(text)
        if match:
            years = re.findall(r"\b(\d{4})\b", match.group(1))
            if years:
                return int(years[-1])

    for pattern in _PERIOD_YEAR_PATTERNS:
        match = pattern.search(text)
        if match:
            return int(match.group(1))

    match = re.search(r"\b(?:19|20)\d{2}\b", text)
    return int(match.group(0)) if match else None


def extract_reporting_year(
    text: str, metrics: Optional[List[Dict[str, Any]]] = None
) -> Optional[int]:
    """Determines the reporting year from the document, never from a form."""
    raw_period, _iso = extract_period_end(text)
    if raw_period:
        year = year_from_period(raw_period)
        if year:
            return year

    for pattern in _PERIOD_YEAR_PATTERNS:
        match = pattern.search(text or "")
        if match:
            return int(match.group(1))

    # Fall back to the period stored on the extracted metrics, but only when
    # every metric agrees on a single year.
    metric_years = set()
    for metric in metrics or []:
        year = year_from_period(metric.get("period"))
        if year:
            metric_years.add(year)
    if len(metric_years) == 1:
        return metric_years.pop()
    return None


# ---------------------------------------------------------------------------
# Identity assembly and reference gate
# ---------------------------------------------------------------------------


def extract_document_identity(
    text: str, metrics: Optional[List[Dict[str, Any]]] = None
) -> Dict[str, Any]:
    """Builds the identity block from the document text and metrics."""
    period_raw, period_iso = extract_period_end(text)
    return {
        "company_name": extract_company_name(text),
        "entity_id": extract_entity_id(text),
        "cik": extract_cik(text),
        "ticker": extract_ticker(text),
        "reporting_year": extract_reporting_year(text, metrics),
        "period_end": period_iso,
        "period_end_raw": period_raw,
        "currency": extract_currency(text),
        "scale": extract_scale(text),
    }


def _not_comparable(
    reason: str, identity: Dict[str, Any], year: Optional[int]
) -> Dict[str, Any]:
    return {
        "comparison_allowed": False,
        "reason": reason,
        "ticker": None,
        "year": year,
        "source": "UNAVAILABLE",
        "cik": None,
        "verified_company_name": None,
        "company_name": identity.get("company_name"),
        "period_end": identity.get("period_end"),
        "currency": identity.get("currency"),
    }


def build_reference(
    identity: Dict[str, Any],
    metrics: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Decides whether the document identifies a verified SEC reference company.

    A reference is allowed only when:

    1. the document explicitly prints a supported ticker or a CIK, or its
       company name matches a known SEC filer exactly;
    2. a reporting year is present;
    3. the currency is USD (SEC company facts are USD);
    4. the stated ticker/CIK and company name do not contradict each other.

    Any failure returns ``comparison_allowed = False`` with a human-readable
    reason. The caller must then skip reconciliation and store no accuracy.
    """
    identity = identity or {}
    reporting_year = identity.get("reporting_year")
    if reporting_year is None:
        reporting_year = extract_reporting_year("", metrics)
    currency = identity.get("currency")

    company_name = identity.get("company_name")
    explicit_ticker = (identity.get("ticker") or "").upper().strip() or None
    explicit_cik = identity.get("cik")

    company_ticker = match_company_to_ticker(company_name)
    cik_ticker = _CIK_TO_TICKER.get(explicit_cik) if explicit_cik else None

    if explicit_ticker and explicit_cik:
        if resolve_cik(explicit_ticker) != resolve_cik(explicit_cik):
            return _not_comparable(
                "The document states a ticker and CIK that do not refer to the "
                "same SEC registrant.",
                identity,
                reporting_year,
            )

    if explicit_ticker:
        if resolve_cik(explicit_ticker) is None:
            return _not_comparable(
                f"The document states ticker {explicit_ticker}, but it is not in "
                "the verified SEC reference registry.",
                identity,
                reporting_year,
            )
        if company_ticker and explicit_ticker and company_ticker != explicit_ticker:
            return _not_comparable(
                f"The document company name ({company_name}) does not match the "
                f"stated ticker {explicit_ticker}.",
                identity,
                reporting_year,
            )
        official_ticker_name = COMPANY_NAMES.get(explicit_ticker)
        if (
            company_name
            and official_ticker_name
            and not registrant_names_match(company_name, official_ticker_name)
        ):
            return _not_comparable(
                f"The document company name ({company_name}) could not be "
                f"verified against the stated ticker {explicit_ticker}.",
                identity,
                reporting_year,
            )
        reference_ticker = explicit_ticker
        source = "DOCUMENT_TICKER"
    elif explicit_cik:
        if resolve_cik(explicit_cik) is None:
            return _not_comparable(
                f"The document CIK {explicit_cik} could not be resolved.",
                identity,
                reporting_year,
            )
        if company_ticker and cik_ticker and company_ticker != cik_ticker:
            return _not_comparable(
                f"The document company name ({company_name}) does not match the "
                f"stated CIK {explicit_cik}.",
                identity,
                reporting_year,
            )
        official_cik_name = COMPANY_NAMES.get(cik_ticker) if cik_ticker else None
        if (
            company_name
            and official_cik_name
            and not registrant_names_match(company_name, official_cik_name)
        ):
            return _not_comparable(
                f"The document company name ({company_name}) could not be "
                f"verified against the stated CIK {explicit_cik}.",
                identity,
                reporting_year,
            )
        # A valid CIK is authoritative even when the company name is not in the
        # local alias registry. For an unregistered CIK the SEC registrant name
        # is verified from the official company-facts payload during
        # reconciliation, so an exact local name match is not required here.
        reference_ticker = cik_ticker or explicit_cik
        source = "DOCUMENT_CIK"
    elif company_ticker:
        reference_ticker = company_ticker
        source = "COMPANY_NAME_MATCH"
    else:
        return _not_comparable(
            "No SEC ticker, CIK, or verified company name could be identified "
            "in the document.",
            identity,
            reporting_year,
        )

    if reporting_year is None:
        return _not_comparable(
            "The document reporting year could not be identified.",
            identity,
            None,
        )

    if currency and currency.upper() != "USD":
        return _not_comparable(
            f"The document reports in {currency}; SEC XBRL facts are USD.",
            identity,
            reporting_year,
        )

    return {
        "comparison_allowed": True,
        "reason": None,
        "ticker": reference_ticker,
        "year": int(reporting_year),
        "source": source,
        "cik": resolve_cik(reference_ticker),
        "verified_company_name": COMPANY_NAMES.get(reference_ticker),
        "company_name": company_name,
        "period_end": identity.get("period_end"),
        "currency": currency,
    }


def storage_ticker(identity: Dict[str, Any], reference: Dict[str, Any]) -> str:
    """
    Returns the value stored in ``filing_audits.ticker``.

    When the document identifies a verified SEC reference, that ticker is
    stored. Otherwise the document's own entity identifier (or company slug)
    is stored, so the row still describes the document without pretending to
    be an SEC ticker.
    """
    if reference.get("comparison_allowed") and reference.get("ticker"):
        return str(reference["ticker"]).upper()

    entity_id = identity.get("entity_id")
    if entity_id:
        cleaned = re.sub(r"[^A-Za-z0-9._-]", "", str(entity_id)).upper()
        if cleaned:
            return cleaned[:40]

    company_name = identity.get("company_name")
    if company_name:
        slug = re.sub(r"[^A-Za-z0-9]+", "-", str(company_name)).strip("-").upper()
        if slug:
            return slug[:40]

    return "UNRESOLVED"


def audit_document_identity(audit: Any) -> Optional[Dict[str, Any]]:
    """
    Returns the identity block for a persisted audit.

    Direct EDGAR audits have no uploaded document and therefore no document
    identity. PDF audits keep the identity that was extracted from the *full*
    document text at intake (``documents.identity_json``). Older rows that
    predate that column fall back to re-reading the stored preview, so they are
    still classified honestly without rewriting the database.
    """
    if audit is None or getattr(audit, "document_id", None) is None:
        return None

    metrics = [
        metric.to_dict() for metric in (getattr(audit, "metrics", None) or [])
    ]

    stored_identity = getattr(audit, "document_identity", None)
    if not isinstance(stored_identity, dict) or not stored_identity:
        text = getattr(audit, "document_text_preview", None) or ""
        stored_identity = extract_document_identity(text, metrics)

    identity = dict(stored_identity)
    # Recompute the reference gate on every read so legacy rows and policy
    # changes are reflected without mutating stored data.
    reference = build_reference(identity, metrics)

    document_ticker = (identity.get("ticker") or "").upper().strip() or None
    document_cik = identity.get("cik") or None
    reference_ticker = reference.get("ticker")
    reference_cik = reference.get("cik")

    return {
        **identity,
        # Provenance is explicit: document-printed values are never conflated
        # with values resolved from the verified SEC registrant.
        "ticker_source": "DOCUMENT" if document_ticker else (
            "SEC_RESOLVED" if reference_ticker else None
        ),
        "cik_source": "DOCUMENT" if document_cik else (
            "SEC_RESOLVED" if reference_cik else None
        ),
        "reference_ticker": reference_ticker,
        "reference_year": reference.get("year"),
        "reference_cik": reference_cik,
        "reference_company": reference.get("verified_company_name"),
        "reference_source": reference.get("source") or "UNAVAILABLE",
        "comparison_allowed": bool(reference.get("comparison_allowed")),
        "unavailable_reason": reference.get("reason"),
    }
