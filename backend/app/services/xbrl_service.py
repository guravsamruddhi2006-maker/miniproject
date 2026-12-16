"""
SEC EDGAR XBRL Company Facts Service.

Retrieves official financial facts from the SEC EDGAR company-facts API and
reconciles extracted filing metrics against them.

The curated ``XBRL_GROUND_TRUTH_CACHE`` is an offline snapshot of official
10-K figures. It is used first for deterministic operation and tests. Live SEC
requests are made for uncached tickers/periods, numeric CIKs, or when
``SEC_XBRL_REFRESH=1``. If no reliable data is available the service returns an
explicit "unavailable" result. It never fabricates facts or a default accuracy
score.
"""
import os
import re
import time
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple

import httpx

SEC_TIMEOUT_SECONDS = float(os.getenv("SEC_TIMEOUT_SECONDS", "5"))
SEC_USER_AGENT = os.getenv(
    "SEC_USER_AGENT",
    "FinancialFilingAuditorBot/1.0 (academic.project@college.edu)",
)

SEC_HEADERS = {
    "User-Agent": SEC_USER_AGENT,
    "Accept": "application/json",
    "Accept-Encoding": "gzip, deflate",
}

#: Total attempts (initial request + retries) for transient SEC failures.
SEC_MAX_ATTEMPTS = max(1, int(os.getenv("SEC_MAX_ATTEMPTS", "3")))
#: Linear backoff between retries. Kept small because SEC EDGAR is interactive.
SEC_RETRY_BACKOFF_SECONDS = float(
    os.getenv("SEC_RETRY_BACKOFF_SECONDS", "0.5")
)
#: How long a successful company-facts payload may be reused in-process.
SEC_FACTS_CACHE_TTL_SECONDS = float(
    os.getenv("SEC_FACTS_CACHE_TTL_SECONDS", "3600")
)

#: In-process cache of official company-facts payloads, keyed by 10-digit CIK.
#: SEC company facts change only when a new filing is published, so reusing the
#: payload for an hour avoids hammering EDGAR during review-page refreshes.
_SEC_FACTS_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}


CIK_MAPPING = {
    "AAPL": "0000320193",
    "MSFT": "0000789019",
    "TSLA": "0001318605",
    "NVDA": "0001045810",
    "GOOGL": "0001652044",
    "AMZN": "0001018724",
    "META": "0001326801",
}

#: Official registrant names for the verified CIKs above. Used to show the
#: company identity that the SEC reference actually refers to.
COMPANY_NAMES = {
    "AAPL": "Apple Inc.",
    "MSFT": "Microsoft Corporation",
    "TSLA": "Tesla, Inc.",
    "NVDA": "NVIDIA Corporation",
    "GOOGL": "Alphabet Inc.",
    "AMZN": "Amazon.com, Inc.",
    "META": "Meta Platforms, Inc.",
}

#: Balance-sheet facts are point-in-time (instant) facts; income-statement and
#: cash-flow facts cover a fiscal year (duration). Comparing a duration value
#: with an instant value would be meaningless, so the type is explicit.
METRIC_FACT_TYPES: Dict[str, str] = {
    "Total Revenue": "duration",
    "Net Income": "duration",
    "Operating Cash Flow": "duration",
    "Gross Profit": "duration",
    "Operating Income": "duration",
    "Diluted EPS": "duration",
    "Total Assets": "instant",
    "Total Liabilities": "instant",
    "Shareholders' Equity": "instant",
    "Cash and Cash Equivalents": "instant",
}

#: Fiscal period end for each curated annual snapshot. These are the actual
#: 10-K balance-sheet dates, not assumed calendar year ends.
CURATED_PERIOD_ENDS: Dict[str, Dict[str, str]] = {
    "AAPL": {"2023": "2023-09-30", "2022": "2022-09-24"},
    "MSFT": {"2023": "2023-06-30"},
    "TSLA": {"2023": "2023-12-31"},
    "NVDA": {"2024": "2024-01-28"},
    "AMZN": {"2023": "2023-12-31"},
    "META": {"2023": "2023-12-31"},
    "GOOGL": {"2023": "2023-12-31"},
}

# Curated ground-truth XBRL Company Facts (official figures from SEC 10-K filings)
XBRL_GROUND_TRUTH_CACHE: Dict[str, Dict[str, Dict[str, float]]] = {
    "AAPL": {
        "2023": {
            "Total Revenue": 383285000000.0,
            "Net Income": 96995000000.0,
            "Operating Cash Flow": 110543000000.0,
            "Total Assets": 352583000000.0,
            "Total Liabilities": 290437000000.0,
            "Shareholders' Equity": 62146000000.0,
            "Gross Profit": 169148000000.0,
            "Operating Income": 114301000000.0,
            "Diluted EPS": 6.13,
        },
        "2022": {
            "Total Revenue": 394328000000.0,
            "Net Income": 99803000000.0,
            "Operating Cash Flow": 122151000000.0,
            "Total Assets": 352755000000.0,
            "Total Liabilities": 302083000000.0,
            "Shareholders' Equity": 50672000000.0,
            "Gross Profit": 170782000000.0,
            "Operating Income": 119437000000.0,
            "Diluted EPS": 6.11,
        },
    },
    "MSFT": {
        "2023": {
            "Total Revenue": 211915000000.0,
            "Net Income": 72361000000.0,
            "Operating Cash Flow": 87582000000.0,
            "Total Assets": 411976000000.0,
            "Total Liabilities": 205753000000.0,
            "Shareholders' Equity": 206223000000.0,
            "Gross Profit": 146052000000.0,
            "Operating Income": 88523000000.0,
            "Diluted EPS": 9.68,
        },
    },
    "TSLA": {
        "2023": {
            "Total Revenue": 96773000000.0,
            "Net Income": 14997000000.0,
            "Operating Cash Flow": 13256000000.0,
            "Total Assets": 106618000000.0,
            "Total Liabilities": 43009000000.0,
            "Shareholders' Equity": 63609000000.0,
            "Gross Profit": 17660000000.0,
            "Operating Income": 8891000000.0,
            "Diluted EPS": 4.30,
        },
    },
    "NVDA": {
        "2024": {
            "Total Revenue": 60922000000.0,
            "Net Income": 29760000000.0,
            "Operating Cash Flow": 28090000000.0,
            "Total Assets": 65728000000.0,
            "Total Liabilities": 22750000000.0,
            "Shareholders' Equity": 42978000000.0,
            "Gross Profit": 44301000000.0,
            "Operating Income": 32972000000.0,
            "Diluted EPS": 11.93,
        },
    },
    "AMZN": {
        "2023": {
            "Total Revenue": 574785000000.0,
            "Net Income": 30425000000.0,
            "Operating Cash Flow": 84946000000.0,
            "Total Assets": 527854000000.0,
            "Total Liabilities": 326090000000.0,
            "Shareholders' Equity": 201764000000.0,
            "Gross Profit": 270046000000.0,
            "Operating Income": 36852000000.0,
            "Diluted EPS": 2.90,
        },
    },
    "META": {
        "2023": {
            "Total Revenue": 134902000000.0,
            "Net Income": 39098000000.0,
            "Operating Cash Flow": 71113000000.0,
            "Total Assets": 229623000000.0,
            "Total Liabilities": 76442000000.0,
            "Shareholders' Equity": 153181000000.0,
            "Gross Profit": 109257000000.0,
            "Operating Income": 46751000000.0,
            "Diluted EPS": 14.87,
        },
    },
    "GOOGL": {
        "2023": {
            "Total Revenue": 307394000000.0,
            "Net Income": 73795000000.0,
            "Operating Cash Flow": 101746000000.0,
            "Total Assets": 402392000000.0,
            "Total Liabilities": 119420000000.0,
            "Shareholders' Equity": 282972000000.0,
            "Gross Profit": 174302000000.0,
            "Operating Income": 84293000000.0,
            "Diluted EPS": 5.80,
        },
    },
}

# Concept fallbacks in priority order. Different filers use different us-gaap
# tags for the same economic metric.
CONCEPT_MAP: Dict[str, List[Tuple[str, str]]] = {
    "Total Revenue": [
        ("Revenues", "USD"),
        ("RevenueFromContractWithCustomerExcludingAssessedTax", "USD"),
        ("RevenueFromContractWithCustomerIncludingAssessedTax", "USD"),
        ("SalesRevenueNet", "USD"),
    ],
    "Net Income": [
        ("NetIncomeLoss", "USD"),
        ("ProfitLoss", "USD"),
    ],
    "Operating Cash Flow": [
        ("NetCashProvidedByUsedInOperatingActivities", "USD"),
        (
            "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
            "USD",
        ),
    ],
    "Total Assets": [("Assets", "USD")],
    "Total Liabilities": [("Liabilities", "USD")],
    "Shareholders' Equity": [
        ("StockholdersEquity", "USD"),
        (
            "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
            "USD",
        ),
    ],
    "Cash and Cash Equivalents": [
        ("CashAndCashEquivalentsAtCarryingValue", "USD"),
        (
            "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
            "USD",
        ),
    ],
    "Gross Profit": [("GrossProfit", "USD")],
    "Operating Income": [("OperatingIncomeLoss", "USD")],
    "Diluted EPS": [
        ("EarningsPerShareDiluted", "USD/shares"),
        ("EarningsPerShareBasicAndDiluted", "USD/shares"),
    ],
}

SUPPORTED_ANNUAL_FORMS = {"10-K", "10-K/A"}


def normalise_cik(value: Any) -> Optional[str]:
    """
    Normalises a CIK to the SEC's 10-digit zero-padded form.

    Accepts ``789019``, ``0000789019`` and ``CIK0000789019``. Returns ``None``
    for anything that is not a numeric CIK, so an arbitrary alphanumeric entity
    identifier is never mistaken for one.
    """
    raw = str(value or "").strip().upper()
    if not re.fullmatch(r"(?:CIK)?\s*\d{1,10}", raw):
        return None
    digits = re.sub(r"\D", "", raw)
    if not digits or len(digits) > 10:
        return None
    return digits.zfill(10)


def resolve_cik(ticker: str) -> Optional[str]:
    """
    Resolves a supported ticker or a numeric CIK to a zero-padded 10-digit CIK.
    """
    cleaned = (ticker or "").strip().upper()
    if not cleaned:
        return None
    if cleaned.isdigit():
        return normalise_cik(cleaned)
    # Accept the "CIK0000789019" form without treating arbitrary alphanumeric
    # identifiers (for example a fictional entity ID) as numeric CIKs.
    prefixed = re.fullmatch(r"CIK\s*0*(\d{1,10})", cleaned)
    if prefixed:
        return normalise_cik(prefixed.group(1))
    return CIK_MAPPING.get(cleaned)


def clear_sec_facts_cache() -> None:
    """Clears the in-process SEC company-facts cache (used by tests)."""
    _SEC_FACTS_CACHE.clear()


def _cache_get(cik: str) -> Optional[Dict[str, Any]]:
    entry = _SEC_FACTS_CACHE.get(cik)
    if entry is None:
        return None
    cached_at, payload = entry
    if time.monotonic() - cached_at > SEC_FACTS_CACHE_TTL_SECONDS:
        _SEC_FACTS_CACHE.pop(cik, None)
        return None
    return payload


def _cache_set(cik: str, payload: Dict[str, Any]) -> None:
    if SEC_FACTS_CACHE_TTL_SECONDS <= 0:
        return
    _SEC_FACTS_CACHE[cik] = (time.monotonic(), payload)


#: Tokens that carry no registrant identity in a company name.
_NAME_STOPWORDS = {
    "the",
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
    "class",
    "common",
    "stock",
}


def _name_tokens(name: Optional[str]) -> List[str]:
    """Returns significant lowercase tokens from a registrant name."""
    text = re.sub(r"[^a-z0-9\s]", " ", (name or "").lower())
    return [
        token
        for token in text.split()
        if token and token not in _NAME_STOPWORDS
    ]


def registrant_names_match(
    document_name: Optional[str], sec_entity_name: Optional[str]
) -> bool:
    """
    Conservatively checks that a document company name refers to the SEC
    registrant returned for its CIK.

    Exact token equality, containment, and a high token overlap are accepted so
    legal-name variants (``MICROSOFT CORPORATION`` vs ``Microsoft Corp.``) pass,
    while a genuinely different company is rejected. An empty name cannot be
    verified and is therefore not treated as a match.
    """
    left = _name_tokens(document_name)
    right = _name_tokens(sec_entity_name)
    if not left or not right:
        return False
    if left == right:
        return True
    left_set, right_set = set(left), set(right)
    if left_set.issubset(right_set) or right_set.issubset(left_set):
        return True
    overlap = left_set & right_set
    smaller = min(len(left_set), len(right_set))
    return smaller > 0 and len(overlap) / smaller >= 0.75



def _unit_for_metric(metric_name: str) -> str:
    return "USD/shares" if metric_name == "Diluted EPS" else "USD"


def _annual_fact_for_concept(
    us_gaap: Dict[str, Any],
    concept: str,
    year: int,
    expected_unit: str,
) -> Optional[float]:
    """
    Returns the latest annual fact for a concept whose fiscal period ends in
    ``year``. Quarterly facts and other fiscal years are ignored.
    """
    concept_data = us_gaap.get(concept)
    if not concept_data:
        return None

    units = concept_data.get("units")
    if not isinstance(units, dict):
        return None

    if expected_unit in units:
        unit_entries = [(expected_unit, units[expected_unit])]
    elif expected_unit == "USD/shares":
        unit_entries = [
            (name, entries)
            for name, entries in units.items()
            if "share" in name.lower()
        ]
    else:
        unit_entries = [(name, entries) for name, entries in units.items() if name == "USD"]

    candidates = []
    for _unit_name, entries in unit_entries:
        if not isinstance(entries, list):
            continue
        for item in entries:
            if item.get("form") not in SUPPORTED_ANNUAL_FORMS:
                continue
            end = str(item.get("end") or "")
            if not end.startswith(str(year)):
                continue
            value = item.get("val")
            if value is None:
                continue
            try:
                numeric_value = float(value)
            except (TypeError, ValueError):
                continue
            candidates.append((end, str(item.get("filed") or ""), numeric_value))

    if not candidates:
        return None

    candidates.sort(key=lambda item: (item[0], item[1]))
    return candidates[-1][2]


def _parse_iso_date(value: Optional[str]) -> Optional[date]:
    """Parses an ISO ``YYYY-MM-DD`` date, returning ``None`` when invalid."""
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _annual_fact_details_for_concept(
    us_gaap: Dict[str, Any],
    concept: str,
    year: int,
    expected_unit: str,
    expected_fact_type: str,
    period_end: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """
    Returns the best annual fact for a concept together with its filing
    metadata.

    Selection rules:

    * only 10-K / 10-K/A facts are eligible;
    * duration facts must cover roughly one fiscal year (300-400 days, which
      includes 52/53-week years);
    * instant facts must be point-in-time facts with no start date;
    * when the document supplies a period end, the fact must end on that date
      (a 7-day tolerance handles 52/53-week balance-sheet dates);
    * otherwise the fiscal year metadata is used, not an assumed calendar year.
    """
    concept_data = us_gaap.get(concept)
    if not concept_data:
        return None

    units = concept_data.get("units")
    if not isinstance(units, dict):
        return None

    if expected_unit in units:
        unit_entries = [(expected_unit, units[expected_unit])]
    elif expected_unit == "USD/shares":
        unit_entries = [
            (name, entries)
            for name, entries in units.items()
            if "share" in name.lower()
        ]
    else:
        unit_entries = [
            (name, entries) for name, entries in units.items() if name == "USD"
        ]

    target_end = _parse_iso_date(period_end)
    candidates: List[Dict[str, Any]] = []
    for unit_name, entries in unit_entries:
        if not isinstance(entries, list):
            continue
        for item in entries:
            if item.get("form") not in SUPPORTED_ANNUAL_FORMS:
                continue

            end = str(item.get("end") or "")
            end_date = _parse_iso_date(end)
            if end_date is None:
                continue

            value = item.get("val")
            if value is None:
                continue
            try:
                numeric_value = float(value)
            except (TypeError, ValueError):
                continue

            start = item.get("start")
            start_text = str(start) if start else None
            fiscal_year = item.get("fy")
            fiscal_period = str(item.get("fp") or "").upper()

            if expected_fact_type == "instant" and start_text:
                # A flow fact cannot be used as a balance-sheet instant.
                continue

            duration_verified = False
            if expected_fact_type == "duration":
                if start_text:
                    start_date = _parse_iso_date(start_text)
                    if start_date is None:
                        continue
                    span = (end_date - start_date).days
                    if not 300 <= span <= 400:
                        # Quarterly or partial-period flow: not annual.
                        continue
                    duration_verified = True
                else:
                    # Without a start date, rely on SEC fiscal-period metadata so
                    # a quarterly fact is never mistaken for an annual one.
                    if fiscal_period and fiscal_period != "FY":
                        continue
                    if fiscal_year is not None and int(fiscal_year) != int(year):
                        continue

            period_delta_days: Optional[int] = None
            if target_end is not None:
                period_delta_days = abs((end_date - target_end).days)
                if period_delta_days > 7:
                    # Wrong reporting period: never substitute a different one.
                    continue
            else:
                # No document period: use fiscal-year metadata when present.
                if end_date.year != int(year) and str(fiscal_year or "") != str(year):
                    continue

            candidates.append(
                {
                    "value": numeric_value,
                    "period_end": end,
                    "start": start_text,
                    "filed": str(item.get("filed") or ""),
                    "fact_type": expected_fact_type,
                    "duration_verified": duration_verified,
                    "concept": concept,
                    "unit": unit_name,
                    "accession_number": item.get("accn"),
                    "filing_form": item.get("form"),
                    "fiscal_year": fiscal_year,
                    "fiscal_period": fiscal_period or None,
                    "frame": item.get("frame"),
                    "period_delta_days": period_delta_days,
                }
            )

    if not candidates:
        return None

    if target_end is not None:
        # Prefer an exact period end, then the closest 52/53-week match.
        candidates.sort(
            key=lambda item: (
                item["period_delta_days"] or 0,
                item["filed"] or "",
            )
        )
        return candidates[0]

    candidates.sort(key=lambda item: (item["period_end"], item["filed"] or ""))
    return candidates[-1]


def _collect_annual_period_ends(data: Dict[str, Any]) -> List[str]:
    """
    Returns the annual period ends present in a company-facts payload.

    Used to explain a period mismatch even when no metric could be selected for
    the requested year/date.
    """
    us_gaap = data.get("facts", {}).get("us-gaap", {})
    if not isinstance(us_gaap, dict):
        return []

    ends = set()
    for concept_data in us_gaap.values():
        if not isinstance(concept_data, dict):
            continue
        units = concept_data.get("units")
        if not isinstance(units, dict):
            continue
        for entries in units.values():
            if not isinstance(entries, list):
                continue
            for item in entries:
                if item.get("form") not in SUPPORTED_ANNUAL_FORMS:
                    continue
                end = str(item.get("end") or "")
                end_date = _parse_iso_date(end)
                if end_date is None:
                    continue
                start_text = item.get("start")
                fiscal_period = str(item.get("fp") or "").upper()
                if start_text:
                    start_date = _parse_iso_date(str(start_text))
                    if start_date is None:
                        continue
                    if not 300 <= (end_date - start_date).days <= 400:
                        continue
                elif fiscal_period and fiscal_period != "FY":
                    continue
                ends.add(end)
    return sorted(ends)


def _parse_sec_fact_details(
    data: Dict[str, Any],
    year: int,
    period_end: Optional[str] = None,
) -> Dict[str, Dict[str, Any]]:
    """
    Maps official us-gaap concepts to metric details (value, period, unit, kind).

    The first matching concept for each metric wins, preserving the concept
    fallback priority order. Concept selection is recorded in each detail.
    """
    us_gaap = data.get("facts", {}).get("us-gaap", {})
    if not isinstance(us_gaap, dict):
        return {}

    result: Dict[str, Dict[str, Any]] = {}
    for metric_name, concepts in CONCEPT_MAP.items():
        expected_fact_type = METRIC_FACT_TYPES.get(metric_name, "duration")
        for concept, expected_unit in concepts:
            detail = _annual_fact_details_for_concept(
                us_gaap,
                concept,
                year,
                expected_unit,
                expected_fact_type,
                period_end=period_end,
            )
            if detail is not None:
                result[metric_name] = detail
                break
    return result



def _parse_sec_facts(
    data: Dict[str, Any], year: int, *, period_end: Optional[str] = None
) -> Dict[str, float]:
    """
    Maps official us-gaap concepts to the application's metric names.

    Kept as the float-only compatibility view used by ``get_xbrl_facts`` and
    older callers. Reconciliation itself uses ``_parse_sec_fact_details`` so it
    can verify period end, unit, and duration/instant kind.
    """
    details = _parse_sec_fact_details(data, year, period_end=period_end)
    return {
        metric_name: detail["value"] for metric_name, detail in details.items()
    }


def _retry_after_seconds(response: Any) -> Optional[float]:
    """Returns a bounded ``Retry-After`` delay when the SEC supplies one."""
    headers = getattr(response, "headers", None) or {}
    raw = headers.get("Retry-After") if hasattr(headers, "get") else None
    if raw is None:
        return None
    try:
        delay = float(raw)
    except (TypeError, ValueError):
        return None
    return max(0.0, min(delay, 5.0))


def _fetch_company_facts_payload(
    cik: str,
) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """
    Requests the official SEC company-facts payload for a CIK.

    Successful payloads are cached in-process for
    ``SEC_FACTS_CACHE_TTL_SECONDS`` so review-page refreshes do not repeatedly
    download the same multi-megabyte document. Transient failures (timeout,
    connection error, HTTP 429, HTTP 5xx) are retried with a small linear
    backoff. Non-transient failures (404, 403, malformed JSON) are reported
    immediately and never fabricated around.
    """
    cached = _cache_get(cik)
    if cached is not None:
        return cached, None

    url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
    last_reason: Optional[str] = None

    for attempt in range(1, SEC_MAX_ATTEMPTS + 1):
        try:
            with httpx.Client(
                timeout=SEC_TIMEOUT_SECONDS,
                follow_redirects=True,
                headers=SEC_HEADERS,
            ) as client:
                response = client.get(url)
        except httpx.TimeoutException:
            last_reason = (
                f"SEC EDGAR did not respond within {SEC_TIMEOUT_SECONDS:g} "
                "seconds."
            )
            response = None
        except httpx.RequestError as exc:
            last_reason = (
                f"Could not reach SEC EDGAR ({exc.__class__.__name__})."
            )
            response = None

        if response is not None:
            status_code = int(getattr(response, "status_code", 0) or 0)

            if status_code == 200:
                try:
                    payload = response.json()
                except ValueError:
                    return (
                        None,
                        "SEC EDGAR returned a response that was not valid JSON.",
                    )
                if not isinstance(payload, dict) or not isinstance(
                    payload.get("facts"), dict
                ):
                    return (
                        None,
                        "SEC EDGAR returned a malformed company-facts payload "
                        "(missing a facts object).",
                    )
                payload_cik = normalise_cik(payload.get("cik") or cik)
                if payload_cik and payload_cik != cik:
                    return (
                        None,
                        f"SEC EDGAR returned facts for CIK {payload_cik}, not the "
                        f"requested CIK {cik}.",
                    )
                _cache_set(cik, payload)
                return payload, None

            if status_code == 404:
                return (
                    None,
                    f"SEC EDGAR has no company facts for CIK {cik} (HTTP 404).",
                )
            if status_code == 403:
                return (
                    None,
                    "SEC EDGAR denied the request (HTTP 403). Check that "
                    "SEC_USER_AGENT contains a descriptive application name and "
                    "contact address.",
                )
            if status_code == 429:
                last_reason = (
                    "SEC EDGAR rate limit reached (HTTP 429). Please try again "
                    "later."
                )
            elif 500 <= status_code < 600:
                last_reason = (
                    f"SEC EDGAR returned HTTP {status_code} for CIK {cik}."
                )
            else:
                return (
                    None,
                    f"SEC EDGAR returned HTTP {status_code} for CIK {cik}.",
                )

        if attempt < SEC_MAX_ATTEMPTS:
            delay = SEC_RETRY_BACKOFF_SECONDS * attempt
            if response is not None:
                delay = _retry_after_seconds(response) or delay
            if delay > 0:
                time.sleep(delay)

    return None, last_reason or (
        f"SEC EDGAR company facts for CIK {cik} are unavailable."
    )


def _entity_name_from_payload(payload: Optional[Dict[str, Any]]) -> Optional[str]:
    """Returns the official registrant name from a company-facts payload."""
    if not isinstance(payload, dict):
        return None
    for key in ("entityName", "companyName", "name"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _available_annual_periods_text(payload: Dict[str, Any]) -> str:
    """Formats nearby annual period ends for an unavailable-period message."""
    ends = _collect_annual_period_ends(payload)
    if not ends:
        return ""
    return ", ".join(ends[-6:])


def _period_unavailable_reason(
    payload: Dict[str, Any], year: int, period_end: Optional[str]
) -> str:
    available = _available_annual_periods_text(payload)
    if period_end:
        base = (
            f"No annual SEC XBRL fact was found for the period ending "
            f"{period_end} (fiscal year {year})."
        )
    else:
        base = f"No annual SEC XBRL facts were found for fiscal year {year}."
    if available:
        base += f" Available annual period ends: {available}."
    return base


def _fetch_live_facts(
    cik: str, year: int, *, period_end: Optional[str] = None
) -> Tuple[Dict[str, float], Optional[str]]:
    """
    Fetches official SEC company facts for a CIK. Returns the facts plus an
    optional human-readable reason when they are unavailable.
    """
    payload, reason = _fetch_company_facts_payload(cik)
    if reason is not None:
        return {}, reason

    facts = _parse_sec_facts(payload or {}, year, period_end=period_end)
    if not facts:
        return {}, _period_unavailable_reason(payload or {}, year, period_end)
    return facts, None


def _fetch_live_fact_details(
    cik: str, year: int, *, period_end: Optional[str] = None
) -> Tuple[Dict[str, Dict[str, Any]], Optional[str]]:
    """Fetches live SEC facts with their period, unit, and fact kind."""
    payload, reason = _fetch_company_facts_payload(cik)
    if reason is not None:
        return {}, reason

    details = _parse_sec_fact_details(
        payload or {}, year, period_end=period_end
    )
    if not details:
        return {}, _period_unavailable_reason(payload or {}, year, period_end)
    return details, None


def get_xbrl_facts(
    ticker: str, year: int
) -> Tuple[Dict[str, float], str, Optional[str]]:
    """
    Returns ``(facts, source, reason)``.

    ``source`` is one of ``SEC_EDGAR_CACHED``, ``SEC_EDGAR_LIVE``, or
    ``UNAVAILABLE``. ``reason`` explains why a live refresh did not produce
    data, or why no data is available at all.
    """
    ticker_clean = (ticker or "").upper().strip()
    year_key = str(year)
    cached = XBRL_GROUND_TRUTH_CACHE.get(ticker_clean, {}).get(year_key)
    refresh = os.getenv("SEC_XBRL_REFRESH", "0") == "1"

    live_reason: Optional[str] = None
    if refresh or cached is None:
        cik = resolve_cik(ticker_clean)
        if cik:
            live_facts, live_reason = _fetch_live_facts(cik, year)
            if live_facts:
                return live_facts, "SEC_EDGAR_LIVE", None
        else:
            live_reason = (
                f"No SEC CIK mapping is available for ticker {ticker_clean}."
            )

    if cached:
        return cached, "SEC_EDGAR_CACHED", live_reason

    return {}, "UNAVAILABLE", live_reason or (
        "No SEC XBRL company facts are available for this company and year."
    )


def fetch_xbrl_company_facts(ticker: str, year: int) -> Dict[str, float]:
    """
    Fetches official SEC EDGAR XBRL company facts for the company and year.

    Returns an empty dict when no reliable data is available. It never returns
    a fabricated generic dataset.
    """
    facts, _source, _reason = get_xbrl_facts(ticker, year)
    return facts


def _curated_fact_details(
    ticker: str, year: int, values: Dict[str, float]
) -> Dict[str, Dict[str, Any]]:
    """
    Builds fact details for the curated SEC snapshot.

    The snapshot stores values only, so the fiscal period end and concept name
    come from the curated registry. A missing registry entry leaves the period
    as ``None`` instead of guessing a calendar year end.
    """
    period_end = CURATED_PERIOD_ENDS.get(ticker, {}).get(str(year))
    details: Dict[str, Dict[str, Any]] = {}
    for metric_name, value in values.items():
        concepts = CONCEPT_MAP.get(metric_name) or []
        concept = concepts[0][0] if concepts else metric_name
        unit = _unit_for_metric(metric_name)
        details[metric_name] = {
            "value": float(value),
            "period_end": period_end,
            "start": None,
            "filed": None,
            "fact_type": METRIC_FACT_TYPES.get(metric_name, "duration"),
            "duration_verified": False,
            "concept": concept,
            "unit": unit,
            "fiscal_year": int(year),
            "fiscal_period": "FY",
            "filing_form": "10-K",
            "accession_number": None,
            "curated": True,
        }
    return details


def _reference_metadata(
    *,
    ticker: str,
    year: int,
    cik: Optional[str],
    entity_name: Optional[str],
    period_end: Optional[str],
    source: str,
    verification_status: str,
    reason: Optional[str] = None,
) -> Dict[str, Any]:
    """Builds the verification metadata returned alongside SEC facts."""
    return {
        "ticker": ticker,
        "year": year,
        "cik": cik,
        "entity_name": entity_name,
        "period_end": period_end,
        "source": source,
        "verification_status": verification_status,
        "reason": reason,
    }


def get_verified_xbrl_fact_details(
    ticker: str,
    year: int,
    *,
    period_end: Optional[str] = None,
    document_company_name: Optional[str] = None,
    cik: Optional[str] = None,
) -> Tuple[Dict[str, Dict[str, Any]], str, Optional[str], Dict[str, Any]]:
    """
    Returns ``(fact_details, source, reason, metadata)`` for verified SEC facts.

    Identity resolution is CIK-first: an explicit CIK from the document is used
    even when no ticker is known. The registrant name in the official payload is
    checked against the document's company name, and a contradiction is reported
    instead of comparing two different companies.

    The curated snapshot is an offline copy of official 10-K values and is used
    for known tickers/years so deterministic operation and tests do not depend on
    network access. Live SEC EDGAR company facts are retrieved for every other
    CIK/period.
    """
    ticker_clean = (ticker or "").upper().strip()
    resolved_cik = normalise_cik(cik) if cik else resolve_cik(ticker_clean)
    year_key = str(year)
    cached = XBRL_GROUND_TRUTH_CACHE.get(ticker_clean, {}).get(year_key)
    refresh = os.getenv("SEC_XBRL_REFRESH", "0") == "1"

    if cached is not None and not refresh:
        official_name = COMPANY_NAMES.get(ticker_clean)
        if (
            document_company_name
            and official_name
            and not registrant_names_match(document_company_name, official_name)
        ):
            reason = (
                f"The document company name ({document_company_name}) does not "
                f"match the SEC registrant {official_name} for CIK "
                f"{resolved_cik or 'unknown'}."
            )
            return (
                {},
                "UNAVAILABLE",
                reason,
                _reference_metadata(
                    ticker=ticker_clean,
                    year=year,
                    cik=resolved_cik,
                    entity_name=official_name,
                    period_end=CURATED_PERIOD_ENDS.get(ticker_clean, {}).get(
                        year_key
                    ),
                    source="SEC_EDGAR_CURATED",
                    verification_status="NAME_MISMATCH",
                    reason=reason,
                ),
            )
        return (
            _curated_fact_details(ticker_clean, year, cached),
            "SEC_EDGAR_CACHED",
            None,
            _reference_metadata(
                ticker=ticker_clean,
                year=year,
                cik=resolved_cik,
                entity_name=official_name,
                period_end=CURATED_PERIOD_ENDS.get(ticker_clean, {}).get(year_key),
                source="SEC_EDGAR_CURATED",
                verification_status="VERIFIED",
            ),
        )

    if resolved_cik is None:
        reason = (
            f"No SEC CIK mapping is available for ticker {ticker_clean}."
            if ticker_clean
            else "The document did not identify a SEC CIK or ticker."
        )
        return (
            {},
            "UNAVAILABLE",
            reason,
            _reference_metadata(
                ticker=ticker_clean,
                year=year,
                cik=None,
                entity_name=COMPANY_NAMES.get(ticker_clean),
                period_end=CURATED_PERIOD_ENDS.get(ticker_clean, {}).get(year_key),
                source="UNAVAILABLE",
                verification_status="UNAVAILABLE",
                reason=reason,
            ),
        )

    payload, reason = _fetch_company_facts_payload(resolved_cik)
    if reason is not None:
        return (
            {},
            "UNAVAILABLE",
            reason,
            _reference_metadata(
                ticker=ticker_clean,
                year=year,
                cik=resolved_cik,
                entity_name=None,
                period_end=period_end,
                source="SEC_EDGAR",
                verification_status="UNAVAILABLE",
                reason=reason,
            ),
        )

    entity_name = _entity_name_from_payload(payload)
    if (
        document_company_name
        and entity_name
        and not registrant_names_match(document_company_name, entity_name)
    ):
        mismatch_reason = (
            f"The document company name ({document_company_name}) does not match "
            f"the SEC registrant {entity_name} for CIK {resolved_cik}."
        )
        return (
            {},
            "UNAVAILABLE",
            mismatch_reason,
            _reference_metadata(
                ticker=ticker_clean,
                year=year,
                cik=resolved_cik,
                entity_name=entity_name,
                period_end=period_end,
                source="SEC_EDGAR",
                verification_status="NAME_MISMATCH",
                reason=mismatch_reason,
            ),
        )

    details = _parse_sec_fact_details(
        payload, year, period_end=period_end
    )
    if not details:
        unavailable = _period_unavailable_reason(payload, year, period_end)
        has_other_periods = bool(_available_annual_periods_text(payload))
        period_mismatch = bool(period_end and has_other_periods)
        return (
            {},
            "UNAVAILABLE",
            unavailable,
            _reference_metadata(
                ticker=ticker_clean,
                year=year,
                cik=resolved_cik,
                entity_name=entity_name,
                period_end=period_end,
                source="SEC_EDGAR",
                verification_status=(
                    "PERIOD_MISMATCH" if period_mismatch else "UNAVAILABLE"
                ),
                reason=unavailable,
            ),
        )

    return (
        details,
        "SEC_EDGAR_LIVE",
        None,
        _reference_metadata(
            ticker=ticker_clean,
            year=year,
            cik=resolved_cik,
            entity_name=entity_name,
            period_end=period_end,
            source="SEC_EDGAR",
            verification_status="VERIFIED",
        ),
    )


def get_xbrl_fact_details(
    ticker: str, year: int
) -> Tuple[Dict[str, Dict[str, Any]], str, Optional[str]]:
    """
    Returns ``(fact_details, source, reason)`` for verified SEC facts.

    Compatibility wrapper around :func:`get_verified_xbrl_fact_details` for
    callers that only need the values.
    """
    details, source, reason, _metadata = get_verified_xbrl_fact_details(
        ticker, year
    )
    return details, source, reason





def reconcile_metrics_with_xbrl(
    extracted_metrics: List[Dict[str, Any]],
    ticker: str,
    year: int,
    *,
    reference: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Compares extracted values against official SEC XBRL facts.

    ``reference`` is the document-derived reference identity used by the PDF
    intake workflow. When it is supplied, reconciliation only runs if the
    document identified a verified company and reporting period. A failed gate
    returns ``comparison_status = "NOT_COMPARABLE"``, no accuracy score, and
    ``NOT_COMPARABLE`` items; it never silently compares against a default
    ticker.

    When ``reference`` is ``None`` (the Direct EDGAR workflow), the user's
    explicit ticker/year selection is the reference and behaviour is unchanged.

    Returns itemized reconciliation, an overall score only when at least one
    reliable comparison exists, and explicit availability metadata. Extracted
    metrics with no SEC reference are marked ``NO_XBRL_REFERENCE`` rather than
    treated as matches.
    """
    ticker_clean = (ticker or "").upper().strip()
    reference_ticker = ticker_clean
    reference_year = year
    reference_source = "USER_SELECTED"
    comparison_allowed = True
    comparison_reason: Optional[str] = None
    reference_period_end: Optional[str] = None
    document_company_name: Optional[str] = None
    reference_verified_company: Optional[str] = COMPANY_NAMES.get(ticker_clean)

    if reference is not None:
        document_company_name = reference.get("company_name")
        reference_source = reference.get("source") or "UNAVAILABLE"
        if reference.get("ticker"):
            reference_ticker = str(reference["ticker"]).upper().strip()
        if reference.get("year") is not None:
            reference_year = int(reference["year"])
        comparison_allowed = bool(reference.get("comparison_allowed"))
        comparison_reason = reference.get("reason")
        reference_period_end = reference.get("period_end")
        if not comparison_allowed:
            # Never echo an unrelated stored ticker (for example a legacy AAPL
            # default) as if it were the document's reference identity. Keep a
            # non-SEC entity identifier only because it cannot be confused with
            # a different registrant.
            reference_ticker = (reference.get("ticker") or "").upper().strip()
            if not reference_ticker and resolve_cik(ticker_clean) is None:
                reference_ticker = ticker_clean
        reference_verified_company = (
            reference.get("verified_company_name")
            or COMPANY_NAMES.get(reference_ticker)
        )
        if reference_period_end:
            reference_period_end = str(reference_period_end)

    reference_cik = (
        normalise_cik(reference.get("cik"))
        if reference is not None and reference.get("cik")
        else resolve_cik(reference_ticker)
    )
    reference_company = (
        reference_verified_company
        or document_company_name
        or (reference_ticker or None)
    )

    base: Dict[str, Any] = {
        "ticker": reference_ticker,
        "year": reference_year,
        "overall_accuracy_percentage": None,
        "accuracy_method": None,
        "total_metrics_compared": 0,
        # Phase 5 compatibility aliases. They describe the same reconciliation
        # and keep older consumers working.
        "matched_metrics_count": 0,
        "items": [],
        "itemized_reconciliation": [],
        "data_available": False,
        "source": "UNAVAILABLE",
        "unavailable_reason": comparison_reason,
        "comparison_allowed": comparison_allowed,
        "comparison_status": "UNAVAILABLE",
        "verification_status": "UNAVAILABLE",
        "verification_source": None,
        "reference_company": reference_company,
        "reference_company_official": reference_verified_company,
        "reference_ticker": reference_ticker,
        "reference_year": reference_year,
        "reference_cik": reference_cik,
        "reference_period_end": reference_period_end,
        "reference_source": reference_source,
        "document_company_name": document_company_name,
    }

    # No verified reference identity: extraction may have succeeded, but there
    # is nothing legitimate to verify against. Never substitute another company.
    if not comparison_allowed:
        items = _not_comparable_items(extracted_metrics, comparison_reason)
        base.update(
            {
                "items": items,
                "itemized_reconciliation": items,
                "comparison_status": "NOT_COMPARABLE",
                "verification_status": "UNAVAILABLE",
            }
        )
        return base

    ground_truth, source, reason, verification = get_verified_xbrl_fact_details(
        reference_ticker,
        reference_year,
        period_end=reference_period_end,
        document_company_name=document_company_name,
        cik=reference_cik,
    )

    # Use the official registrant name and CIK that the SEC actually returned,
    # rather than a locally guessed label.
    base["reference_company_official"] = (
        verification.get("entity_name") or reference_verified_company
    )
    if verification.get("cik"):
        base["reference_cik"] = verification["cik"]
        reference_cik = verification["cik"]
    base["verification_source"] = verification.get("source")
    if verification.get("period_end") and not base.get("reference_period_end"):
        base["reference_period_end"] = verification["period_end"]
        reference_period_end = str(verification["period_end"])

    # The document's registrant name contradicts the official SEC registrant.
    if verification.get("verification_status") == "NAME_MISMATCH":
        mismatch_reason = reason or (
            "The document company name does not match the SEC registrant for "
            f"CIK {reference_cik}."
        )
        items = _not_comparable_items(extracted_metrics, mismatch_reason)
        base.update(
            {
                "items": items,
                "itemized_reconciliation": items,
                "source": source,
                "unavailable_reason": mismatch_reason,
                "comparison_status": "NAME_MISMATCH",
                "verification_status": "NAME_MISMATCH",
            }
        )
        return base

    # No SEC facts at all: report the absence honestly, with no accuracy score.
    if not ground_truth:
        items = _no_reference_items(extracted_metrics, reason)
        period_mismatch = verification.get("verification_status") == "PERIOD_MISMATCH"
        base.update(
            {
                "items": items,
                "itemized_reconciliation": items,
                "source": source,
                "unavailable_reason": reason,
                "comparison_status": (
                    "PERIOD_MISMATCH" if period_mismatch else "NOT_AVAILABLE"
                ),
                "verification_status": (
                    "NOT_COMPARABLE"
                    if period_mismatch
                    else verification.get("verification_status", "UNAVAILABLE")
                ),
            }
        )
        return base

    # A document period that disagrees with every SEC fact cannot be compared,
    # even if the fiscal year is correct. This blocks, for example, an Apple
    # FY2023 document dated 31 December 2023 against Apple's 30 September facts.
    known_fact_periods = {
        detail.get("period_end")
        for detail in ground_truth.values()
        if detail.get("period_end")
    }
    reference_date = _parse_iso_date(reference_period_end)
    period_matches = False
    if reference_date and known_fact_periods:
        for fact_end in known_fact_periods:
            fact_date = _parse_iso_date(fact_end)
            if fact_date and abs((fact_date - reference_date).days) <= 7:
                period_matches = True
                break
    if reference_period_end and known_fact_periods and not period_matches:
        fact_period_text = ", ".join(sorted(known_fact_periods))
        mismatch_reason = (
            f"The document reports period end {reference_period_end}, but the "
            f"SEC facts for {reference_ticker} FY{reference_year} end on "
            f"{fact_period_text}. Comparison is blocked because the reporting "
            "periods do not match."
        )
        items = _not_comparable_items(extracted_metrics, mismatch_reason)
        base.update(
            {
                "items": items,
                "itemized_reconciliation": items,
                "data_available": True,
                "source": source,
                "unavailable_reason": mismatch_reason,
                "comparison_status": "PERIOD_MISMATCH",
                "verification_status": "NOT_COMPARABLE",
            }
        )
        return base

    items: List[Dict[str, Any]] = []
    total_score = 0.0
    matched_count = 0
    first_block_reason: Optional[str] = None

    for metric in extracted_metrics:
        name = metric.get("name")
        extracted_value = float(metric.get("value", 0.0))
        unit = metric.get("unit") or _unit_for_metric(name)
        detail = ground_truth.get(name)
        expected_fact_type = METRIC_FACT_TYPES.get(name)

        if detail is None:
            items.append(
                _build_item(
                    name,
                    extracted_value,
                    unit,
                    status="NO_XBRL_REFERENCE",
                    reason=(
                        "No official SEC XBRL fact was found for this metric "
                        "and period."
                    ),
                )
            )
            continue

        xbrl_value = float(detail["value"])
        fact_type = detail.get("fact_type")
        fact_period_end = detail.get("period_end")

        # Duration (annual flow) and instant (point-in-time balance) facts are
        # not interchangeable.
        if (
            expected_fact_type
            and fact_type
            and expected_fact_type != fact_type
        ):
            block_reason = (
                f"Extracted {name} is a {expected_fact_type} measure, but the "
                f"SEC fact is a {fact_type} fact."
            )
            first_block_reason = first_block_reason or block_reason
            items.append(
                _build_item(
                    name,
                    extracted_value,
                    unit,
                    detail=detail,
                    status="NOT_COMPARABLE",
                    reason=block_reason,
                )
            )
            continue

        # Never compare values expressed in a different currency/unit.
        if not _is_compatible_unit(name, unit):
            block_reason = (
                f"Extracted unit {unit} cannot be compared with the SEC "
                f"reference unit {detail.get('unit') or _unit_for_metric(name)}."
            )
            first_block_reason = first_block_reason or block_reason
            items.append(
                _build_item(
                    name,
                    extracted_value,
                    unit,
                    detail=detail,
                    status="NOT_COMPARABLE",
                    reason=block_reason,
                )
            )
            continue

        # Never compare a metric whose stated period differs from the fact.
        period_reason = _metric_period_mismatch(
            metric.get("period"), reference_year, fact_period_end
        )
        if period_reason:
            first_block_reason = first_block_reason or period_reason
            items.append(
                _build_item(
                    name,
                    extracted_value,
                    unit,
                    detail=detail,
                    status="NOT_COMPARABLE",
                    reason=period_reason,
                )
            )
            continue

        # A 1,000x/1,000,000x difference is a unit-scale error, not a financial
        # variance. Report it as not comparable instead of a 99% discrepancy.
        scale_factor = _scale_ratio_mismatch(extracted_value, xbrl_value)
        if scale_factor is not None:
            block_reason = (
                f"Extracted value and SEC value differ by a factor of "
                f"{scale_factor:,.0f}, which indicates a unit-scale mismatch. "
                "Variance is not calculated."
            )
            first_block_reason = first_block_reason or block_reason
            items.append(
                _build_item(
                    name,
                    extracted_value,
                    unit,
                    detail=detail,
                    status="NOT_COMPARABLE",
                    reason=block_reason,
                )
            )
            continue

        difference = abs(extracted_value - xbrl_value)
        item_reason: Optional[str] = None

        if xbrl_value == 0:
            percentage_diff = None
            status = "NOT_COMPARABLE"
            score = None
            item_reason = "The SEC reference value is zero, so variance is undefined."
            first_block_reason = first_block_reason or item_reason
        else:
            percentage_diff = round((difference / abs(xbrl_value)) * 100, 2)
            if percentage_diff < 0.1:
                status = "EXACT_MATCH"
                score = 100.0
            elif percentage_diff < 2.0:
                status = "WITHIN_TOLERANCE"
                score = 95.0
            elif percentage_diff < 10.0:
                status = "MINOR_DISCREPANCY"
                score = 75.0
            else:
                status = "DISCREPANCY"
                score = 40.0

        if score is not None:
            total_score += score
            matched_count += 1

        items.append(
            _build_item(
                name,
                extracted_value,
                unit,
                detail=detail,
                status=status,
                verified=status in {"EXACT_MATCH", "WITHIN_TOLERANCE"},
                difference=difference,
                percentage_diff=percentage_diff,
                comparable=score is not None,
                reason=item_reason,
            )
        )

    overall_accuracy = (
        round(total_score / matched_count, 1) if matched_count > 0 else None
    )
    comparison_status = "AVAILABLE" if matched_count > 0 else "NOT_COMPARABLE"
    verification_status = "VERIFIED" if matched_count > 0 else "NOT_COMPARABLE"

    base.update(
        {
            "overall_accuracy_percentage": overall_accuracy,
            "accuracy_method": (
                "mean_of_per_metric_scores_v1" if matched_count > 0 else None
            ),
            "total_metrics_compared": matched_count,
            "matched_metrics_count": matched_count,
            "items": items,
            "itemized_reconciliation": items,
            "data_available": True,
            "source": source,
            "unavailable_reason": None if matched_count > 0 else (
                first_block_reason
                or "No extracted metric could be compared against the SEC facts."
            ),
            "comparison_status": comparison_status,
            "verification_status": verification_status,
        }
    )
    return base


_MONTH_DATE_RE = re.compile(
    r"\b([A-Za-z]{3,9})\s+(\d{1,2}),\s+(\d{4})\b"
)


def _period_date(value: Optional[str]) -> Optional[date]:
    """Parses a month-name date (for example ``September 30, 2023``)."""
    if not value:
        return None
    match = _MONTH_DATE_RE.search(str(value))
    if not match:
        return None
    raw = f"{match.group(1)} {match.group(2)}, {match.group(3)}"
    for fmt in ("%B %d, %Y", "%b %d, %Y"):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    return None


def _metric_period_mismatch(
    metric_period: Optional[str],
    reference_year: Optional[int],
    fact_period_end: Optional[str],
) -> Optional[str]:
    """
    Returns a reason when the extracted period cannot belong to the SEC fact.

    A full month-name date must match the fact's period end exactly. A bare
    fiscal year must match both the reference year and the fact's year.
    """
    if not metric_period:
        # No period printed on the metric line: the reference gate already
        # validated the document period, so the value may still be compared.
        return None

    metric_date = _period_date(metric_period)
    if metric_date is not None:
        if fact_period_end:
            fact_date = _parse_iso_date(fact_period_end)
            if fact_date is None or abs((metric_date - fact_date).days) > 7:
                return (
                    f"Extracted period {metric_period} does not match the SEC "
                    f"fact period end {fact_period_end}."
                )
        return None

    metric_year = _period_year(metric_period)
    if metric_year is None:
        return None
    if reference_year and metric_year != reference_year:
        return (
            f"Extracted period {metric_period} does not match the SEC fiscal "
            f"year {reference_year}."
        )
    if fact_period_end:
        fact_date = _parse_iso_date(fact_period_end[:10])
        if fact_date is not None and fact_date.year not in {
            metric_year,
            metric_year + 1,
        }:
            return (
                f"Extracted period {metric_period} does not match the SEC fact "
                f"period end {fact_period_end}."
            )
    return None


def _scale_ratio_mismatch(
    extracted_value: float, xbrl_value: float
) -> Optional[float]:
    """Detects an obvious 1,000x/1,000,000x/1,000,000,000x scale error."""
    if extracted_value == 0 or xbrl_value == 0:
        return None
    high = max(abs(extracted_value), abs(xbrl_value))
    low = min(abs(extracted_value), abs(xbrl_value))
    if low == 0:
        return None
    ratio = high / low
    for factor in (1_000.0, 1_000_000.0, 1_000_000_000.0):
        if abs(ratio - factor) / factor <= 0.02:
            return factor
    return None


def _build_item(
    name: Optional[str],
    extracted_value: float,
    unit: str,
    *,
    detail: Optional[Dict[str, Any]] = None,
    status: str,
    verified: bool = False,
    difference: Optional[float] = None,
    percentage_diff: Optional[float] = None,
    comparable: bool = False,
    reason: Optional[str] = None,
) -> Dict[str, Any]:
    """Builds one reconciliation row, including comparability diagnostics."""
    return {
        "metric_name": name,
        "extracted_value": extracted_value,
        "xbrl_value": float(detail["value"]) if detail else None,
        "difference": difference,
        "percentage_diff": percentage_diff,
        "variance_percentage": percentage_diff,
        "status": status,
        "verified": verified,
        "unit": unit,
        "comparable": comparable,
        "concept": detail.get("concept") if detail else None,
        "fact_type": (
            detail.get("fact_type")
            if detail
            else METRIC_FACT_TYPES.get(name or "")
        ),
        "reference_period_end": detail.get("period_end") if detail else None,
        # Filing-level provenance for every matched fact. This makes the
        # comparison auditable without re-downloading the SEC payload.
        "start_date": detail.get("start") if detail else None,
        "end_date": detail.get("period_end") if detail else None,
        "fiscal_year": detail.get("fiscal_year") if detail else None,
        "fiscal_period": detail.get("fiscal_period") if detail else None,
        "filing_form": detail.get("filing_form") if detail else None,
        "accession_number": detail.get("accession_number") if detail else None,
        "filing_date": detail.get("filed") if detail else None,
        "xbrl_unit": detail.get("unit") if detail else None,
        "reason": reason,
    }


def _period_year(value: Optional[str]) -> Optional[int]:
    """Returns the four-digit year printed in a period label, if any."""
    if not value:
        return None
    match = re.search(r"\b(?:19|20)\d{2}\b", str(value))
    return int(match.group(0)) if match else None


def _is_compatible_unit(metric_name: str, unit: Optional[str]) -> bool:
    """True only when the extracted unit can be compared with USD XBRL facts."""
    normalised = (unit or "").upper().replace(" ", "")
    if metric_name == "Diluted EPS":
        return "USD" in normalised and "SHARE" in normalised
    return normalised == "USD"


def _not_comparable_items(
    extracted_metrics: List[Dict[str, Any]],
    reason: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Builds explicit NOT_COMPARABLE rows when no verified reference exists."""
    items: List[Dict[str, Any]] = []
    for metric in extracted_metrics:
        name = metric.get("name")
        items.append(
            _build_item(
                name,
                float(metric.get("value", 0.0)),
                metric.get("unit") or _unit_for_metric(name),
                status="NOT_COMPARABLE",
                reason=reason,
            )
        )
    return items


def _no_reference_items(
    extracted_metrics: List[Dict[str, Any]],
    reason: Optional[str],
) -> List[Dict[str, Any]]:
    """Builds rows when a verified company exists but no SEC facts were found."""
    items: List[Dict[str, Any]] = []
    for metric in extracted_metrics:
        name = metric.get("name")
        items.append(
            _build_item(
                name,
                float(metric.get("value", 0.0)),
                metric.get("unit") or _unit_for_metric(name),
                status="NO_XBRL_REFERENCE",
                reason=reason,
            )
        )
    return items
