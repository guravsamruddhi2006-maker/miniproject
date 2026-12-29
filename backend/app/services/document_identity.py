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
    r"legal\s+name|issuer\s+name|organization\s+name)\b"
    r"\s*(?:[:\-]\s*)?(.+?)\s*$",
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

#: A ticker label must be followed by an actual symbol, not a generic table
#: heading or placeholder. The pattern still accepts the common cover-page
#: forms "Trading symbol AAPL", "Ticker: AAPL" and "Ticker Name: AAPL".
_TICKER_RE = re.compile(
    r"\b(?:ticker(?:[ \t]+(?:symbol|code|name))?|trading[ \t]+symbol|"
    r"stock[ \t]+symbol)\b"
    # "Trading Symbol(s)" is a table heading, never a ticker symbol.
    r"(?!\s*\(\s*s\s*\))"
    # Stay on the same line: a bare heading such as "Ticker Name" must never
    # capture the first word of the next line (for example "Apple") as a symbol.
    r"[ \t]*(?:[:\-=\u2013\u2014][ \t]*)?\(?([A-Za-z]{1,5})\)?\b",
    re.IGNORECASE,
)

_EXCHANGE_TICKER_RE = re.compile(
    r"\b(?:NASDAQ|NYSE(?:\s+American)?|AMEX|OTC)\s*[:\-]\s*"
    r"\(?([A-Za-z]{1,5})\)?\b",
    re.IGNORECASE,
)

#: SEC cover-page share-class rows print the ticker immediately before the
#: exchange name, for example
#: "Common Stock, $0.00001 par value per share AAPL The Nasdaq Stock Market LLC"
#: or "Common stock, $0.00000625 par value per share MSFT NASDAQ".
#: The row must describe a class of share, which keeps unrelated prose such as
#: "MSFT NASDAQ" from being treated as a cover-page ticker.
_COVER_SHARE_CLASS_RE = re.compile(
    r"\b(?:common\s+(?:stock|shares?)|ordinary\s+(?:shares?|stock)|"
    r"class\s+[a-z]\s+(?:common\s+)?(?:stock|shares?)|capital\s+stock|"
    r"preferred\s+stock|depositary\s+shares?)\b",
    re.IGNORECASE,
)
_COVER_TICKER_ROW_RE = re.compile(
    r"\b([A-Z]{1,5})\s+(?:(?:The|THE)\s+)?(?:"
    r"(?:Nasdaq|NASDAQ)(?:\s+Global\s+Select\s+Market|\s+Stock\s+Market|\s+Capital\s+Market)?|"
    r"(?:NYSE|Nyse)(?:\s+American)?|"
    r"(?:New\s+York\s+Stock\s+Exchange|NEW\s+YORK\s+STOCK\s+EXCHANGE)|"
    r"AMEX|Amex|OTC(?:QX)?|Cboe(?:\s+[A-Z]+)?)\b"
)

#: Words that appear after a "Ticker"/"Ticker Name" label but are headings or
#: placeholders, never a real exchange ticker. Rejecting them prevents generic
#: form labels such as "Ticker: NAME" from entering the SEC reference gate.
_GENERIC_TICKER_VALUES = {
    "NAME",
    "COMPANY",
    "CORPORATION",
    "CORP",
    "INC",
    "LTD",
    "TICKER",
    "SYMBOL",
    "STOCK",
    "TRADING",
    "EXCHANGE",
    "MARKET",
    "ISSUER",
    "REGISTRANT",
    "SECURITY",
    "COMMON",
    "CLASS",
    "SHARES",
    "SHARE",
    "ORDINARY",
    "CUSIP",
    "ISIN",
    "NONE",
    "NULL",
    "EMPTY",
    "UNKNOWN",
    "TBD",
    "NA",
    "NONE",
    "XXX",
    "XXXX",
    "NASDAQ",
    "NYSE",
    "AMEX",
    "OTC",
    "THE",
    "AND",
    "FOR",
    "OF",
    "TO",
    "IN",
    "ON",
    "AT",
    "AS",
    "PER",
    "USD",
    "EUR",
    "GBP",
    "JPY",
    "CAD",
    "AUD",
    "CHF",
    "CNY",
    "INR",
}

#: Placeholder strings that must never be accepted as a company name either.
_GENERIC_COMPANY_VALUES = {
    "name",
    "company",
    "company name",
    "legal company name",
    "legal name",
    "registrant",
    "registrant name",
    "issuer",
    "issuer name",
    "ticker",
    "ticker name",
    "ticker symbol",
    "n/a",
    "na",
    "none",
    "null",
    "unknown",
    "not found",
    "not found in document",
}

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
            r"\(\s*(?:in\s+)?thousands?\s*\)|"
            r"\b(?:USD|EUR|GBP|JPY|CAD|AUD|CHF|CNY|INR)\s+thousands?\b|"
            r"\bthousands?\s+of\s+(?:USD|dollars?|euros?|pounds?)\b)",
            re.IGNORECASE,
        ),
        "thousands",
    ),
    (
        re.compile(
            r"(?:\b(?:in|amounts\s+in|dollars\s+in|figures\s+in|"
            r"expressed\s+in|presented\s+in)\s+millions?\b|"
            r"\(\s*(?:in\s+)?millions?\s*\)|"
            r"\b(?:USD|EUR|GBP|JPY|CAD|AUD|CHF|CNY|INR)\s+millions?\b|"
            r"\bmillions?\s+of\s+(?:USD|dollars?|euros?|pounds?)\b)",
            re.IGNORECASE,
        ),
        "millions",
    ),
    (
        re.compile(
            r"(?:\b(?:in|amounts\s+in|dollars\s+in|figures\s+in|"
            r"expressed\s+in|presented\s+in)\s+billions?\b|"
            r"\(\s*(?:in\s+)?billions?\s*\)|"
            r"\b(?:USD|EUR|GBP|JPY|CAD|AUD|CHF|CNY|INR)\s+billions?\b|"
            r"\bbillions?\s+of\s+(?:USD|dollars?|euros?|pounds?)\b)",
            re.IGNORECASE,
        ),
        "billions",
    ),
]

#: "number of shares ... reflected in thousands" describes share counts, not
#: the presentation scale of the monetary amounts.
_SHARE_COUNT_SCALE_CONTEXT_RE = re.compile(
    r"(?:number\s+of\s+shares?|shares?\s+(?:are\s+|which\s+are\s+)?"
    r"(?:reflected|shown|stated)|share\s+(?:counts?|amounts?)|per\s+share)"
    r"[^.;]{0,80}$",
    re.IGNORECASE,
)

#: Headings printed on an SEC cover page that are never the registrant name.
_SEC_HEADING_RE = re.compile(
    r"(?:united\s+states\s+securities\s+and\s+exchange\s+commission|"
    r"securities\s+and\s+exchange\s+commission|washington\s*,?\s*d\.?\s*c\.?|"
    r"exact\s+name\s+of\s+registrant|"
    r"^\s*(?:united\s+states|table\s+of\s+contents)\s*$)",
    re.IGNORECASE,
)

#: A registrant name printed immediately above the SEC "Exact name of
#: registrant as specified in its charter" caption.
_REGISTRANT_CAPTION_RE = re.compile(
    r"^([^\n]{2,120})\n\s*\(?\s*exact\s+name\s+of\s+registrant[^\n]*$",
    re.IGNORECASE | re.MULTILINE,
)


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


def _is_generic_company_placeholder(candidate: Optional[str]) -> bool:
    if not candidate:
        return True
    cleaned = re.sub(r"\s+", " ", str(candidate).strip().strip(":-|,;")).lower()
    return cleaned in _GENERIC_COMPANY_VALUES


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


def _is_credible_company_candidate(candidate: Optional[str]) -> bool:
    """Rejects cover-page headings, prose fragments and caption artefacts."""
    if not candidate:
        return False
    if len(candidate) > 120:
        return False
    if _is_generic_company_placeholder(candidate):
        return False
    if _SEC_HEADING_RE.search(candidate):
        return False
    if re.match(
        r"^(?:united\s+states|securities\s+and\s+exchange\s+commission|"
        r"washington\b|table\s+of\s+contents|form\s+10-[kq]\b|part\s+[ivx]+\b)",
        candidate,
        re.IGNORECASE,
    ):
        return False
    if re.search(
        r"\b(?:therein|herein|thereof|whereof|named\s+therein)\b",
        candidate,
        re.IGNORECASE,
    ):
        return False
    words = candidate.split()
    if not words or len(words) > 10:
        return False
    first = candidate[0]
    if first.islower():
        # Brand names such as eBay/iRobot are allowed; prose fragments such as
        # "d therein." or lowercase sentences are not.
        if len(candidate) < 2 or not candidate[1].isupper():
            return False
    if candidate.endswith("."):
        last_word = re.sub(r"[^A-Za-z]", "", words[-1]).lower()
        if last_word not in _LEGAL_SUFFIXES:
            return False
    return True


def _extract_cover_row_ticker(text: str) -> Optional[str]:
    """Extracts a ticker printed in an SEC cover-page share-class row."""
    for line in (text or "").splitlines():
        if not _COVER_SHARE_CLASS_RE.search(line):
            continue
        for match in _COVER_TICKER_ROW_RE.finditer(line):
            value = match.group(1).upper()
            if value in _GENERIC_TICKER_VALUES:
                continue
            return value
    return None


def extract_company_name(text: str) -> Optional[str]:
    """Returns the first plausible company heading in the document text."""
    # An explicit label is the strongest signal and preserves the document's
    # own wording (e.g. "Legal company name Microsoft Corporation").
    labelled = _COMPANY_NAME_LABEL_RE.search(text or "")
    if labelled:
        candidate = _clean_company_candidate(labelled.group(1))
        if _is_credible_company_candidate(candidate):
            return candidate

    # SEC cover pages print the registrant directly above the caption
    # "(Exact name of registrant as specified in its charter)".
    caption = _REGISTRANT_CAPTION_RE.search(text or "")
    if caption:
        candidate = _clean_company_candidate(caption.group(1))
        if _is_credible_company_candidate(candidate):
            return candidate

    # Search the cover-page region first, so exhibit captions far later in
    # the document cannot win over the cover heading.
    cover_text = (text or "")[:12000]
    for raw_line in cover_text.splitlines():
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

        if not _is_credible_company_candidate(candidate):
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

    # Fall back to the full document for non-SEC annual reports whose company
    # heading appears after a long cover section.
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        candidate = re.split(
            r"\b(?:form\s+10-[kq]|annual\s+report|quarterly\s+report)\b",
            line,
            flags=re.IGNORECASE,
        )[0]
        candidate = _clean_company_candidate(candidate)
        if not _is_credible_company_candidate(candidate):
            continue
        if _COMPANY_LINE_REJECT_RE.search(candidate):
            continue
        if _COMPANY_SUFFIX_RE.search(candidate):
            return candidate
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
    source = text or ""
    # SEC cover pages often place the ticker in the share-class table row
    # rather than directly after a "Trading symbol" label.
    cover_row_ticker = _extract_cover_row_ticker(source)
    if cover_row_ticker:
        return cover_row_ticker
    for pattern in (_TICKER_RE, _EXCHANGE_TICKER_RE):
        for match in pattern.finditer(source):
            value = match.group(1).upper()
            # Guard against table headings / placeholders such as "Ticker Name",
            # "Ticker: NAME", "Ticker: COMPANY" and "Ticker: N/A".
            if value in _GENERIC_TICKER_VALUES:
                continue
            if "symbol(s)" in match.group(0).lower():
                continue
            if match.end() < len(source) and source[match.end()] in "/\\":
                continue
            if len(value) == 1 and value in {"A", "I"} and match.start() > 0:
                # A single-letter ticker is legal, but only accept it when it
                # is clearly printed as a symbol, not as an article.
                before = source[max(0, match.start() - 40):match.start()]
                if not re.search(r"(?:ticker|symbol|NASDAQ|NYSE|AMEX|OTC)\s*[:\-]?\s*$", before, re.IGNORECASE):
                    continue
            return value
    return None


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
    source = text or ""
    for pattern, label in _SCALE_PATTERNS:
        for match in pattern.finditer(source):
            prefix = source[max(0, match.start() - 90):match.start()]
            if _SHARE_COUNT_SCALE_CONTEXT_RE.search(prefix):
                continue
            counts[label] = counts.get(label, 0) + 1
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


_QUARTERLY_DOCUMENT_RE = re.compile(
    r"\b(?:form\s+10-[qQ]|quarterly\s+report|quarter\s+ended|"
    r"(?:three|3|six|6|nine|9)\s+months?\s+ended|"
    r"three\s+months?|fiscal\s+quarter|unaudited\s+quarter)\b",
    re.IGNORECASE,
)
_ANNUAL_DOCUMENT_RE = re.compile(
    r"\b(?:form\s+10-[kK]|annual\s+report|year\s+ended|"
    r"fiscal\s+year(?:\s+ended)?|full\s+year)\b",
    re.IGNORECASE,
)
_PERIOD_MONTHS_RE = [
    (re.compile(r"\b(?:nine|9)\s+months?\s+ended\b", re.IGNORECASE), 9),
    (re.compile(r"\b(?:six|6)\s+months?\s+ended\b", re.IGNORECASE), 6),
    (re.compile(r"\b(?:three|3)\s+months?\s+ended\b", re.IGNORECASE), 3),
    (re.compile(r"\b(?:fiscal\s+)?quarter\s+ended\b", re.IGNORECASE), 3),
]


def _cover_document_period_type(text: str) -> Optional[str]:
    """
    Determines the filing's reporting duration from its cover page.

    Annual 10-Ks routinely discuss "three months" or "quarter" in MD&A,
    footnotes and exhibits. Those body mentions must not reclassify the filing
    as a quarterly report, so the explicit cover-page form marker wins.
    """
    head = (text or "")[:12000]
    if re.search(
        r"\bform\s+10-k\b|\bannual\s+report\s+pursuant\b|"
        r"\bfor\s+the\s+(?:fiscal\s+)?year\s+ended\b",
        head,
        re.IGNORECASE,
    ):
        return "annual"
    if re.search(
        r"\bform\s+10-q\b|\bquarterly\s+report\s+pursuant\b|"
        r"\bfor\s+the\s+(?:quarterly\s+)?period\s+ended\b",
        head,
        re.IGNORECASE,
    ):
        return "quarterly"
    return None


def extract_period_type(text: str) -> Optional[str]:
    """
    Returns ``"quarterly"`` or ``"annual"`` when the document clearly states
    its reporting duration. Returns ``None`` when no reliable cue is present.
    """
    source = text or ""
    cover_type = _cover_document_period_type(source)
    if cover_type:
        return cover_type
    if _QUARTERLY_DOCUMENT_RE.search(source):
        return "quarterly"
    if _ANNUAL_DOCUMENT_RE.search(source):
        return "annual"
    return None


def extract_period_months(text: str) -> Optional[int]:
    """Returns the number of months covered by a quarterly/YTD document."""
    source = text or ""
    if _cover_document_period_type(source) == "annual":
        return 12
    for pattern, months in _PERIOD_MONTHS_RE:
        if pattern.search(source):
            return months
    if _QUARTERLY_DOCUMENT_RE.search(source):
        return 3
    if _ANNUAL_DOCUMENT_RE.search(source):
        return 12
    return None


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
        "period_type": extract_period_type(text),
        "period_months": extract_period_months(text),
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
        "period_type": identity.get("period_type"),
        "period_months": identity.get("period_months"),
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
    ticker_cik = resolve_cik(explicit_ticker) if explicit_ticker else None

    normalised_explicit_cik = resolve_cik(explicit_cik) if explicit_cik else None
    if explicit_ticker and explicit_cik:
        if ticker_cik is not None and ticker_cik != normalised_explicit_cik:
            return _not_comparable(
                "The document states a ticker and CIK that do not refer to the "
                "same SEC registrant.",
                identity,
                reporting_year,
            )
        # Even when the printed ticker is not in the local registry, a known CIK
        # has a canonical ticker; a different printed ticker contradicts it.
        if (
            cik_ticker
            and explicit_ticker != cik_ticker
            and ticker_cik != normalised_explicit_cik
        ):
            return _not_comparable(
                f"The document states ticker {explicit_ticker}, but SEC CIK "
                f"{normalised_explicit_cik} belongs to {cik_ticker}. The ticker "
                "and CIK do not refer to the same SEC registrant.",
                identity,
                reporting_year,
            )

    # A verified CIK is authoritative. A ticker is also checked against it so
    # the two identifiers must agree; when both are present and agree, the CIK
    # branch records the canonical SEC identity.
    if explicit_cik and normalised_explicit_cik is not None:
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
        # is verified from the official submissions/company-facts payload
        # during reconciliation, so an exact local name match is not required
        # here.
        reference_ticker = cik_ticker or explicit_ticker or explicit_cik
        source = "DOCUMENT_CIK"
    elif explicit_ticker:
        if ticker_cik is None:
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
        return _not_comparable(
            f"The document CIK {explicit_cik} could not be resolved.",
            identity,
            reporting_year,
        )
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
        # Preserve an explicitly printed CIK when the ticker is not in the local
        # registry and therefore cannot resolve back to a CIK by itself.
        "cik": resolve_cik(reference_ticker) or normalised_explicit_cik,
        "verified_company_name": COMPANY_NAMES.get(reference_ticker),
        "company_name": company_name,
        "period_end": identity.get("period_end"),
        "period_type": identity.get("period_type"),
        "period_months": identity.get("period_months"),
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
