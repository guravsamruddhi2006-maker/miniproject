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

CIK_MAPPING = {
    "AAPL": "0000320193",
    "MSFT": "0000789019",
    "TSLA": "0001318605",
    "NVDA": "0001045810",
    "GOOGL": "0001652044",
    "AMZN": "0001018724",
    "META": "0001326801",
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


def resolve_cik(ticker: str) -> Optional[str]:
    """
    Resolves a supported ticker or a numeric CIK to a zero-padded 10-digit CIK.
    """
    cleaned = (ticker or "").strip().upper()
    if not cleaned:
        return None
    if cleaned.isdigit():
        return cleaned.zfill(10)
    return CIK_MAPPING.get(cleaned)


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


def _parse_sec_facts(data: Dict[str, Any], year: int) -> Dict[str, float]:
    """
    Maps official us-gaap concepts to the application's metric names.
    """
    us_gaap = data.get("facts", {}).get("us-gaap", {})
    if not isinstance(us_gaap, dict):
        return {}

    result: Dict[str, float] = {}
    for metric_name, concepts in CONCEPT_MAP.items():
        for concept, expected_unit in concepts:
            value = _annual_fact_for_concept(
                us_gaap, concept, year, expected_unit
            )
            if value is not None:
                result[metric_name] = value
                break
    return result


def _fetch_live_facts(
    cik: str, year: int
) -> Tuple[Dict[str, float], Optional[str]]:
    """
    Fetches official SEC company facts for a CIK. Returns the facts plus an
    optional human-readable reason when they are unavailable.

    No retries are performed: SEC EDGAR rate limits and outages are reported,
    not hammered.
    """
    url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"

    try:
        with httpx.Client(
            timeout=SEC_TIMEOUT_SECONDS,
            follow_redirects=True,
            headers=SEC_HEADERS,
        ) as client:
            response = client.get(url)
    except httpx.TimeoutException:
        return {}, (
            f"SEC EDGAR did not respond within {SEC_TIMEOUT_SECONDS:g} seconds."
        )
    except httpx.RequestError as exc:
        return {}, f"Could not reach SEC EDGAR ({exc.__class__.__name__})."

    if response.status_code == 429:
        return {}, (
            "SEC EDGAR rate limit reached (HTTP 429). Please try again later."
        )
    if response.status_code == 403:
        return {}, (
            "SEC EDGAR denied the request (HTTP 403). Check that SEC_USER_AGENT "
            "contains a descriptive application name and contact address."
        )
    if response.status_code == 404:
        return {}, f"SEC EDGAR has no company facts for CIK {cik} (HTTP 404)."
    if response.status_code != 200:
        return {}, (
            f"SEC EDGAR returned HTTP {response.status_code} for CIK {cik}."
        )

    try:
        payload = response.json()
    except ValueError:
        return {}, "SEC EDGAR returned a response that was not valid JSON."

    facts = _parse_sec_facts(payload, year)
    if not facts:
        return {}, (
            f"No annual XBRL facts were found for fiscal year {year} in the "
            "SEC company facts."
        )
    return facts, None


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


def reconcile_metrics_with_xbrl(
    extracted_metrics: List[Dict[str, Any]],
    ticker: str,
    year: int,
) -> Dict[str, Any]:
    """
    Compares extracted values against official SEC XBRL facts.

    Returns itemized reconciliation, an overall score only when at least one
    reliable comparison exists, and explicit availability metadata. Extracted
    metrics with no SEC reference are marked ``NO_XBRL_REFERENCE`` rather than
    treated as matches.
    """
    ground_truth, source, reason = get_xbrl_facts(ticker, year)
    items: List[Dict[str, Any]] = []
    total_score = 0.0
    matched_count = 0

    for metric in extracted_metrics:
        name = metric.get("name")
        extracted_value = float(metric.get("value", 0.0))
        xbrl_value = ground_truth.get(name)
        unit = metric.get("unit") or _unit_for_metric(name)

        if xbrl_value is None:
            items.append(
                {
                    "metric_name": name,
                    "extracted_value": extracted_value,
                    "xbrl_value": None,
                    "difference": None,
                    "percentage_diff": None,
                    "variance_percentage": None,
                    "status": "NO_XBRL_REFERENCE",
                    "verified": False,
                    "unit": unit,
                }
            )
            continue

        difference = abs(extracted_value - xbrl_value)

        if xbrl_value == 0:
            percentage_diff = None
            status = "NOT_COMPARABLE"
            score = None
        else:
            percentage_diff = round(
                (difference / abs(xbrl_value)) * 100, 2
            )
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
            {
                "metric_name": name,
                "extracted_value": extracted_value,
                "xbrl_value": xbrl_value,
                "difference": difference,
                "percentage_diff": percentage_diff,
                "variance_percentage": percentage_diff,
                "status": status,
                "verified": status in {"EXACT_MATCH", "WITHIN_TOLERANCE"},
                "unit": unit,
            }
        )

    overall_accuracy = (
        round(total_score / matched_count, 1) if matched_count > 0 else None
    )

    return {
        "ticker": (ticker or "").upper().strip(),
        "year": year,
        "overall_accuracy_percentage": overall_accuracy,
        "total_metrics_compared": matched_count,
        # Phase 5 compatibility aliases. They describe the same reconciliation
        # and keep older consumers working.
        "matched_metrics_count": matched_count,
        "items": items,
        "itemized_reconciliation": items,
        "data_available": bool(ground_truth),
        "source": source,
        "unavailable_reason": reason,
    }
