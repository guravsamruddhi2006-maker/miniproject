"""
Deterministic regression tests for the SEC XBRL reconciliation fix.

All SEC responses are mocked; the autouse fixture in conftest blocks outbound
network access. A genuine live integration check lives in
``test_sec_live_integration.py`` (gated by ``RUN_LIVE_SEC_TESTS=1``).
"""
import io
import uuid

from fastapi.testclient import TestClient
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from app.main import app
from app.services import xbrl_service
from app.services.document_identity import (
    build_reference,
    extract_document_identity,
)
from app.services.xbrl_service import (
    CONCEPT_MAP,
    METRIC_FACT_TYPES,
    _parse_sec_fact_details,
    get_verified_xbrl_fact_details,
    reconcile_metrics_with_xbrl,
)

client = TestClient(app)
PASSWORD = "Password123!"

PERIOD_END = "2025-06-30"
PERIOD_START = "2024-07-01"


def _annual(value, *, start=PERIOD_START, end=PERIOD_END, form="10-K", **kwargs):
    entry = {
        "form": form,
        "start": start,
        "end": end,
        "filed": kwargs.get("filed", "2025-07-30"),
        "val": value,
        "fy": kwargs.get("fy", 2025),
        "fp": kwargs.get("fp", "FY" if form.startswith("10-K") else "Q4"),
        "accn": kwargs.get("accn", "0000950170-25-000001"),
    }
    return entry


def _instant(value, *, end=PERIOD_END, form="10-K", **kwargs):
    return {
        "form": form,
        "end": end,
        "filed": kwargs.get("filed", "2025-07-30"),
        "val": value,
        "fy": kwargs.get("fy", 2025),
        "fp": kwargs.get("fp", "FY" if form.startswith("10-K") else "Q4"),
        "accn": kwargs.get("accn", "0000950170-25-000001"),
    }


def _usd_annual(value, **kwargs):
    return {"units": {"USD": [_annual(value, **kwargs)]}}


def _usd_instant(value, **kwargs):
    return {"units": {"USD": [_instant(value, **kwargs)]}}


def _per_share_annual(value, **kwargs):
    return {"units": {"USD/shares": [_annual(value, **kwargs)]}}


def _shares_annual(value, **kwargs):
    return {"units": {"shares": [_annual(value, **kwargs)]}}


def _full_payload():
    """A complete mock SEC Company Facts payload covering all 43 metrics.

    Monetary values are expressed in actual USD, exactly as the SEC Company
    Facts API publishes them (a company reporting "$1,000 million" in its PDF
    has an XBRL fact of 1,000,000,000).
    """
    m = 1_000_000.0
    us_gaap = {
        # Income statement
        "RevenueFromContractWithCustomerExcludingAssessedTax": _usd_annual(1000 * m),
        "CostOfRevenue": _usd_annual(400 * m),
        "GrossProfit": _usd_annual(600 * m),
        "ResearchAndDevelopmentExpense": _usd_annual(100 * m),
        "SellingGeneralAndAdministrativeExpense": _usd_annual(50 * m),
        "SellingAndMarketingExpense": _usd_annual(30 * m),
        "OperatingExpenses": _usd_annual(180 * m),
        "OperatingIncomeLoss": _usd_annual(420 * m),
        "InterestExpense": _usd_annual(20 * m),
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest": _usd_annual(400 * m),
        "IncomeTaxExpenseBenefit": _usd_annual(80 * m),
        "NetIncomeLoss": _usd_annual(320 * m),
        "EarningsPerShareBasic": _per_share_annual(3.2),
        "EarningsPerShareDiluted": _per_share_annual(3.1),
        "WeightedAverageNumberOfSharesOutstandingBasic": _shares_annual(100_000_000),
        "WeightedAverageNumberOfDilutedSharesOutstanding": _shares_annual(103_000_000),
        "CommonStockDividendsPerShareDeclared": _per_share_annual(1.0),
        # Balance sheet
        "CashAndCashEquivalentsAtCarryingValue": _usd_instant(200 * m),
        "AccountsReceivableNetCurrent": _usd_instant(80 * m),
        "InventoryNet": _usd_instant(30 * m),
        "AssetsCurrent": _usd_instant(400 * m),
        "PropertyPlantAndEquipmentNet": _usd_instant(500 * m),
        "Goodwill": _usd_instant(120 * m),
        "Assets": _usd_instant(1000 * m),
        "AccountsPayableCurrent": _usd_instant(60 * m),
        "LiabilitiesCurrent": _usd_instant(150 * m),
        "LongTermDebtCurrent": _usd_instant(20 * m),
        "LongTermDebtNoncurrent": _usd_instant(200 * m),
        "Liabilities": _usd_instant(600 * m),
        "RetainedEarningsAccumulatedDeficit": _usd_instant(250 * m),
        "StockholdersEquity": _usd_instant(400 * m),
        # Cash flow
        "NetCashProvidedByUsedInOperatingActivities": _usd_annual(350 * m),
        "DepreciationDepletionAndAmortization": _usd_annual(50 * m),
        "NetCashProvidedByUsedInInvestingActivities": _usd_annual(-150 * m),
        "PaymentsToAcquirePropertyPlantAndEquipment": _usd_annual(40 * m),
        "NetCashProvidedByUsedInFinancingActivities": _usd_annual(-120 * m),
        "PaymentsOfDividends": _usd_annual(30 * m),
        "PaymentsForRepurchaseOfCommonStock": _usd_annual(60 * m),
        "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalentsPeriodIncreaseDecreaseIncludingExchangeRateEffect": _usd_annual(80 * m),
    }
    return {
        "cik": 789019,
        "entityName": "MICROSOFT CORP",
        "facts": {"us-gaap": us_gaap},
    }


def _reference(**overrides):
    reference = {
        "comparison_allowed": True,
        "reason": None,
        "ticker": "MSFT",
        "year": 2025,
        "source": "DOCUMENT_CIK",
        "cik": "0000789019",
        "verified_company_name": "Microsoft Corporation",
        "company_name": "MICROSOFT CORPORATION",
        "period_end": PERIOD_END,
        "period_type": "annual",
        "period_months": 12,
        "currency": "USD",
    }
    reference.update(overrides)
    return reference


def _patch_payload(monkeypatch, payload):
    monkeypatch.setattr(
        xbrl_service,
        "_fetch_company_facts_payload",
        lambda cik: (payload, None),
    )


# --------------------------------------------------------------------------- #
# Full metric mapping and derived official facts
# --------------------------------------------------------------------------- #


def test_full_requested_metric_set_is_mapped_to_us_gaap_concepts():
    details = _parse_sec_fact_details(
        _full_payload(), 2025, period_end=PERIOD_END, period_type="annual"
    )

    assert set(details) == set(METRIC_FACT_TYPES) == set(CONCEPT_MAP)
    assert len(details) == 43
    assert (
        details["Total Revenue"]["concept"]
        == "RevenueFromContractWithCustomerExcludingAssessedTax"
    )
    assert details["Cost of Revenue"]["concept"] == "CostOfRevenue"
    assert details["Operating Income"]["concept"] == "OperatingIncomeLoss"
    assert details["Diluted EPS"]["concept"] == "EarningsPerShareDiluted"
    assert details["Diluted EPS"]["unit"] == "USD/shares"
    assert (
        details["Basic Shares Outstanding"]["unit"] == "shares"
    )
    assert details["Total Assets"]["fact_type"] == "instant"
    assert details["Total Assets"]["start"] is None
    assert details["Total Revenue"]["fact_type"] == "duration"
    assert details["Total Revenue"]["start"] == PERIOD_START

    # Derived facts only use official components from the same period.
    m = 1_000_000.0
    assert details["Free Cash Flow"]["value"] == 310 * m  # OCF 350 - capex 40
    assert details["Free Cash Flow"]["taxonomy"] == "derived"
    assert details["Free Cash Flow"]["derived_from"] == [
        "NetCashProvidedByUsedInOperatingActivities",
        "PaymentsToAcquirePropertyPlantAndEquipment",
    ]
    assert details["EBITDA"]["value"] == 470 * m  # 420 + D&A 50
    assert details["Total Debt"]["value"] == 220 * m  # LT 200 + ST 20
    assert details["Working Capital"]["value"] == 250 * m  # 400 - 150


def test_company_extension_taxonomy_concept_is_found():
    payload = {
        "cik": 789019,
        "entityName": "MICROSOFT CORP",
        "facts": {
            "msft": {
                "Goodwill": _usd_instant(120_000_000.0),
            }
        },
    }
    details = _parse_sec_fact_details(
        payload, 2025, period_end=PERIOD_END, period_type="annual"
    )
    assert details["Goodwill"]["value"] == 120_000_000.0
    assert details["Goodwill"]["taxonomy"] == "msft"
    assert details["Goodwill"]["concept"] == "Goodwill"


def test_every_mapped_metric_reconciles_with_canonical_statuses(monkeypatch):
    payload = _full_payload()
    _patch_payload(monkeypatch, payload)
    details = _parse_sec_fact_details(
        payload, 2025, period_end=PERIOD_END, period_type="annual"
    )
    extracted = [
        {
            "name": name,
            "value": detail["value"],
            "unit": detail["unit"],
            "period": "June 30, 2025",
        }
        for name, detail in details.items()
    ]

    report = reconcile_metrics_with_xbrl(
        extracted, "MSFT", 2025, reference=_reference()
    )

    assert report["comparison_status"] == "AVAILABLE"
    assert report["verification_status"] == "VERIFIED"
    assert report["source"] == "SEC_EDGAR_LIVE"
    assert report["verified_company_name"] == "MICROSOFT CORP"
    assert report["verified_ticker"] == "MSFT"
    assert report["verified_cik"] == "0000789019"
    assert report["overall_accuracy_percentage"] == 100.0
    assert report["matched_metrics_count"] == 43
    for item in report["items"]:
        assert item["status"] == "EXACT_MATCH"
        assert item["canonical_status"] == "MATCH"
        assert item["display_status"] == "MATCH"
        assert item["explanation"]
        assert item["concept"]
        assert item["reporting_period"]
        assert item["currency"] in {"USD", None}
        assert item["unit_label"]
        assert item["fact_source"] == "SEC_EDGAR_LIVE"
        assert item["reference_period_end"] == PERIOD_END


# --------------------------------------------------------------------------- #
# Identity: generic placeholders, ticker/CIK verification, CIK preference
# --------------------------------------------------------------------------- #


def test_generic_ticker_placeholders_are_rejected():
    texts = [
        "Ticker: NAME\nApple Inc.\nYear ended September 30, 2023",
        "Ticker Name\nApple Inc.\nYear ended September 30, 2023",
        "Ticker: COMPANY\nApple Inc.\nYear ended September 30, 2023",
        "Symbol: TICKER\nApple Inc.\nYear ended September 30, 2023",
        "Ticker: N/A\nApple Inc.\nYear ended September 30, 2023",
        "Trading symbol: NONE\nApple Inc.\nYear ended September 30, 2023",
    ]
    for text in texts:
        identity = extract_document_identity(text)
        assert identity["ticker"] is None, text
        assert identity["company_name"] == "Apple Inc."
        reference = build_reference(identity)
        # The verified company name still resolves Apple; the placeholder never
        # becomes a verified ticker or is echoed into the reference.
        assert reference["ticker"] == "AAPL"
        assert reference["ticker"] != "NAME"
        assert reference["source"] == "COMPANY_NAME_MATCH"


def test_ticker_and_cik_must_refer_to_the_same_registrant():
    mismatched = """Apple Inc.
Ticker: AAPL
CIK: 0000789019
Year ended September 30, 2023
Currency: USD
Total net sales: 383,285
"""
    reference = build_reference(extract_document_identity(mismatched))
    assert reference["comparison_allowed"] is False
    assert "ticker and CIK" in reference["reason"]

    unknown_ticker = """Apple Inc.
Ticker: FOO
CIK: 0000320193
Year ended September 30, 2023
Currency: USD
Total net sales: 383,285
"""
    reference = build_reference(extract_document_identity(unknown_ticker))
    assert reference["comparison_allowed"] is False
    assert "FOO" in reference["reason"] or "ticker and CIK" in reference["reason"]


def test_verified_cik_is_authoritative_over_a_missing_or_unregistered_ticker():
    text = """COCA COLA CO
CIK: 0000021344
Fiscal year ended December 31, 2023
Currency: USD
Total net sales: 45,754
"""
    identity = extract_document_identity(text)
    reference = build_reference(identity)
    assert identity["cik"] == "0000021344"
    assert reference["comparison_allowed"] is True
    assert reference["cik"] == "0000021344"
    assert reference["source"] == "DOCUMENT_CIK"

    unregistered_ticker = """COCA COLA CO
Ticker: KO
CIK: 0000021344
Fiscal year ended December 31, 2023
Currency: USD
Total net sales: 45,754
"""
    reference = build_reference(extract_document_identity(unregistered_ticker))
    assert reference["comparison_allowed"] is True
    assert reference["cik"] == "0000021344"
    assert reference["ticker"] == "KO"


# --------------------------------------------------------------------------- #
# Normalisation and tolerances
# --------------------------------------------------------------------------- #


def test_parentheses_negatives_and_cash_outflow_signs_are_normalised(monkeypatch):
    _patch_payload(monkeypatch, _full_payload())
    m = 1_000_000.0
    extracted = [
        # PDF prints outflows in parentheses; SEC facts are positive.
        {"name": "Capital Expenditure", "value": -40 * m, "unit": "USD"},
        {"name": "Dividends Paid", "value": -30 * m, "unit": "USD"},
        {"name": "Share Repurchases", "value": -60 * m, "unit": "USD"},
    ]
    report = reconcile_metrics_with_xbrl(
        extracted, "MSFT", 2025, reference=_reference()
    )
    for item in report["items"]:
        assert item["status"] == "EXACT_MATCH"
        assert item["canonical_status"] == "MATCH"
        assert item["sign_normalised"] is True
        assert "sign" in item["explanation"].lower()
    assert report["overall_accuracy_percentage"] == 100.0


def test_rounding_tolerance_and_mismatch_statuses(monkeypatch):
    _patch_payload(monkeypatch, _full_payload())
    m = 1_000_000.0
    extracted = [
        {"name": "Total Revenue", "value": 1000.5 * m, "unit": "USD"},  # 0.05%
        {"name": "Gross Profit", "value": 605.0 * m, "unit": "USD"},  # 0.83%
        {"name": "Net Income", "value": 336.0 * m, "unit": "USD"},  # 5%
        {"name": "Total Assets", "value": 1200.0 * m, "unit": "USD"},  # 20%
    ]
    report = reconcile_metrics_with_xbrl(
        extracted, "MSFT", 2025, reference=_reference()
    )
    by_name = {item["metric_name"]: item for item in report["items"]}

    assert by_name["Total Revenue"]["status"] == "EXACT_MATCH"
    assert by_name["Total Revenue"]["canonical_status"] == "MATCH"
    assert by_name["Gross Profit"]["status"] == "WITHIN_TOLERANCE"
    assert by_name["Gross Profit"]["canonical_status"] == "MATCH"
    assert by_name["Net Income"]["status"] == "MINOR_DISCREPANCY"
    assert by_name["Net Income"]["canonical_status"] == "MISMATCH"
    assert "5.00%" in by_name["Net Income"]["explanation"]
    assert by_name["Total Assets"]["status"] == "DISCREPANCY"
    assert by_name["Total Assets"]["canonical_status"] == "MISMATCH"
    assert {item["canonical_status"] for item in report["items"]} == {
        "MATCH",
        "MISMATCH",
    }


def test_eps_shares_currency_and_scale_are_not_mixed(monkeypatch):
    _patch_payload(monkeypatch, _full_payload())
    m = 1_000_000.0
    extracted = [
        {"name": "Diluted EPS", "value": 3.1, "unit": "USD"},  # missing /share
        {"name": "Total Revenue", "value": 1000 * m, "unit": "USD/share"},
        {"name": "Basic Shares Outstanding", "value": 100_000_000.0, "unit": "USD"},
        {"name": "Total Assets", "value": 1000 * m, "unit": "shares"},
        {"name": "Gross Profit", "value": 600 * m, "unit": "EUR"},
        {"name": "Net Income", "value": 320 * m, "unit": "USD/share"},
    ]
    report = reconcile_metrics_with_xbrl(
        extracted, "MSFT", 2025, reference=_reference()
    )
    assert report["overall_accuracy_percentage"] is None
    assert report["comparison_status"] == "NOT_COMPARABLE"
    for item in report["items"]:
        assert item["status"] == "NOT_COMPARABLE"
        assert item["canonical_status"] == "NOT_COMPARABLE"
        assert item["comparable"] is False
        assert item["percentage_diff"] is None
        assert item["reason"]
    assert "unit" in report["items"][0]["reason"].lower()


def test_scale_mismatch_is_not_scored_as_a_variance(monkeypatch):
    _patch_payload(monkeypatch, _full_payload())
    # PDF reports "1,000" as if it were raw dollars while SEC has $1,000m.
    report = reconcile_metrics_with_xbrl(
        [{"name": "Total Revenue", "value": 1_000.0, "unit": "USD"}],
        "MSFT",
        2025,
        reference=_reference(),
    )
    item = report["items"][0]
    assert item["status"] == "NOT_COMPARABLE"
    assert item["canonical_status"] == "NOT_COMPARABLE"
    assert item["percentage_diff"] is None
    assert "scale" in item["reason"].lower()
    assert report["overall_accuracy_percentage"] is None


# --------------------------------------------------------------------------- #
# Period, duration/instant, annual/quarterly blocks
# --------------------------------------------------------------------------- #


def test_wrong_metric_period_is_blocked(monkeypatch):
    _patch_payload(monkeypatch, _full_payload())
    m = 1_000_000.0
    report = reconcile_metrics_with_xbrl(
        [
            {
                "name": "Total Revenue",
                "value": 1000 * m,
                "unit": "USD",
                "period": "June 30, 2024",
            },
            {
                "name": "Net Income",
                "value": 320 * m,
                "unit": "USD",
                "period": "FY2024",
            },
        ],
        "MSFT",
        2025,
        reference=_reference(),
    )
    assert report["overall_accuracy_percentage"] is None
    assert report["comparison_status"] == "NOT_COMPARABLE"
    for item in report["items"]:
        assert item["status"] == "NOT_COMPARABLE"
        assert item["canonical_status"] == "NOT_COMPARABLE"
        assert "period" in item["reason"].lower()


def test_wrong_document_period_end_is_blocked_before_any_comparison(monkeypatch):
    _patch_payload(monkeypatch, _full_payload())
    report = reconcile_metrics_with_xbrl(
        [{"name": "Total Revenue", "value": 1_000_000_000.0, "unit": "USD"}],
        "MSFT",
        2025,
        reference=_reference(period_end="2024-06-30"),
    )
    assert report["comparison_status"] == "PERIOD_MISMATCH"
    assert report["overall_accuracy_percentage"] is None
    assert report["items"][0]["status"] == "NO_XBRL_REFERENCE"
    assert report["items"][0]["canonical_status"] == "UNAVAILABLE"


def test_instant_fact_cannot_stand_in_for_a_duration_metric_and_vice_versa():
    payload = {
        "cik": 789019,
        "entityName": "MICROSOFT CORP",
        "facts": {
            "us-gaap": {
                # Revenue is a flow concept but is supplied without start/end
                # span (instant shape): must not be used for Total Revenue.
                "Revenues": {"units": {"USD": [_instant(1000.0)]}},
                # Assets is an instant concept but is supplied with a span:
                # must not be used for Total Assets.
                "Assets": {"units": {"USD": [_annual(1000.0)]}},
            }
        },
    }
    details = _parse_sec_fact_details(
        payload, 2025, period_end=PERIOD_END, period_type="annual"
    )
    assert "Total Revenue" not in details
    assert "Total Assets" not in details
    assert details == {}


def test_company_extension_flow_fact_with_span_is_accepted():
    payload = {
        "cik": 789019,
        "entityName": "MICROSOFT CORP",
        "facts": {
            "msft": {
                "Revenues": {
                    "units": {
                        "USD": [
                            _annual(
                                900.0,
                                start="2024-07-01",
                                end="2025-06-30",
                            )
                        ]
                    }
                }
            }
        },
    }
    details = _parse_sec_fact_details(
        payload, 2025, period_end=PERIOD_END, period_type="annual"
    )
    assert details["Total Revenue"]["value"] == 900.0
    assert details["Total Revenue"]["taxonomy"] == "msft"


def _quarterly_payload():
    m = 1_000_000.0
    payload = _full_payload()
    us_gaap = payload["facts"]["us-gaap"]
    # Add 10-Q entries for the same period end. The 3-month flow must be used
    # only for quarterly documents, never for annual ones.
    us_gaap["RevenueFromContractWithCustomerExcludingAssessedTax"]["units"]["USD"].append(
        _annual(
            300 * m,
            start="2025-04-01",
            end="2025-06-30",
            form="10-Q",
            fp="Q4",
        )
    )
    us_gaap["NetIncomeLoss"]["units"]["USD"].append(
        _annual(
            90 * m,
            start="2025-04-01",
            end="2025-06-30",
            form="10-Q",
            fp="Q4",
        )
    )
    us_gaap["Assets"]["units"]["USD"].append(
        _instant(1000 * m, end="2025-06-30", form="10-Q", fp="Q4")
    )
    return payload


def test_annual_and_quarterly_facts_are_never_mixed(monkeypatch):
    m = 1_000_000.0
    payload = _quarterly_payload()
    _patch_payload(monkeypatch, payload)

    annual_details, source, reason, metadata = get_verified_xbrl_fact_details(
        "MSFT",
        2025,
        period_end=PERIOD_END,
        document_company_name="MICROSOFT CORPORATION",
        cik="0000789019",
        period_type="annual",
        period_months=12,
    )
    assert source == "SEC_EDGAR_LIVE"
    assert reason is None
    assert metadata["period_type"] == "annual"
    assert annual_details["Total Revenue"]["value"] == 1000 * m

    quarterly_details, q_source, q_reason, q_metadata = (
        get_verified_xbrl_fact_details(
            "MSFT",
            2025,
            period_end=PERIOD_END,
            document_company_name="MICROSOFT CORPORATION",
            cik="0000789019",
            period_type="quarterly",
            period_months=3,
        )
    )
    assert q_source == "SEC_EDGAR_LIVE"
    assert q_reason is None
    assert q_metadata["period_type"] == "quarterly"
    assert quarterly_details["Total Revenue"]["value"] == 300 * m
    assert quarterly_details["Total Revenue"]["start"] == "2025-04-01"
    assert quarterly_details["Net Income"]["value"] == 90 * m
    assert quarterly_details["Total Assets"]["value"] == 1000 * m

    # Reconcile quarterly document values against the 10-Q facts.
    quarterly_report = reconcile_metrics_with_xbrl(
        [
            {"name": "Total Revenue", "value": 300 * m, "unit": "USD"},
            {"name": "Net Income", "value": 90 * m, "unit": "USD"},
            {"name": "Total Assets", "value": 1000 * m, "unit": "USD"},
        ],
        "MSFT",
        2025,
        reference=_reference(
            period_type="quarterly", period_months=3, period_end=PERIOD_END
        ),
    )
    assert quarterly_report["comparison_status"] == "AVAILABLE"
    assert quarterly_report["overall_accuracy_percentage"] == 100.0
    assert all(
        item["canonical_status"] == "MATCH"
        for item in quarterly_report["items"]
    )

    # An annual document must not be compared with the 3-month facts.
    annual_report = reconcile_metrics_with_xbrl(
        [{"name": "Total Revenue", "value": 300 * m, "unit": "USD"}],
        "MSFT",
        2025,
        reference=_reference(period_type="annual", period_months=12),
    )
    assert annual_report["items"][0]["xbrl_value"] == 1000 * m
    assert annual_report["items"][0]["status"] == "DISCREPANCY"


def test_quarterly_document_against_only_annual_payload_is_not_compared(
    monkeypatch,
):
    # Payload with only annual 10-K facts: a quarterly request must not use
    # them (and curated annual fallback is not allowed for quarterly docs).
    payload = _full_payload()
    _patch_payload(monkeypatch, payload)
    report = reconcile_metrics_with_xbrl(
        [{"name": "Total Revenue", "value": 300_000_000.0, "unit": "USD"}],
        "MSFT",
        2025,
        reference=_reference(
            period_type="quarterly", period_months=3, period_end=PERIOD_END
        ),
    )
    assert report["overall_accuracy_percentage"] is None
    assert report["comparison_status"] == "PERIOD_MISMATCH"
    assert report["items"][0]["status"] == "NO_XBRL_REFERENCE"
    assert report["items"][0]["canonical_status"] == "UNAVAILABLE"


# --------------------------------------------------------------------------- #
# SEC source honesty: live vs cached fallback
# --------------------------------------------------------------------------- #


def test_live_result_is_labelled_live_and_carries_no_fallback_error(monkeypatch):
    _patch_payload(monkeypatch, _full_payload())
    report = reconcile_metrics_with_xbrl(
        [{"name": "Total Revenue", "value": 1_000_000_000.0, "unit": "USD"}],
        "MSFT",
        2025,
        reference=_reference(),
    )
    assert report["source"] == "SEC_EDGAR_LIVE"
    assert report["verification_source"] == "SEC_EDGAR"
    assert report["live_fetch_error"] is None
    assert report["items"][0]["fact_source"] == "SEC_EDGAR_LIVE"


def test_live_failure_uses_explicitly_labelled_cached_fallback(monkeypatch):
    monkeypatch.setattr(
        xbrl_service,
        "_fetch_company_facts_payload",
        lambda cik: (
            None,
            "SEC EDGAR rate limit reached (HTTP 429). Please try again later.",
        ),
    )
    report = reconcile_metrics_with_xbrl(
        [{"name": "Total Revenue", "value": 383_285_000_000.0, "unit": "USD"}],
        "AAPL",
        2023,
        reference={
            "comparison_allowed": True,
            "reason": None,
            "ticker": "AAPL",
            "year": 2023,
            "source": "DOCUMENT_TICKER",
            "cik": "0000320193",
            "verified_company_name": "Apple Inc.",
            "company_name": "Apple Inc.",
            "period_end": "2023-09-30",
            "period_type": "annual",
            "period_months": 12,
            "currency": "USD",
        },
    )
    assert report["source"] == "SEC_EDGAR_CACHED"
    assert report["verification_source"] == "SEC_EDGAR_CURATED"
    assert "rate limit" in (report["live_fetch_error"] or "").lower()
    assert report["items"][0]["fact_source"] == "SEC_EDGAR_CACHED"
    assert report["items"][0]["status"] == "EXACT_MATCH"
    assert report["items"][0]["canonical_status"] == "MATCH"


def test_live_failure_without_cached_period_is_unavailable_never_fabricated(
    monkeypatch,
):
    monkeypatch.setattr(
        xbrl_service,
        "_fetch_company_facts_payload",
        lambda cik: (None, "SEC EDGAR did not respond within 5 seconds."),
    )
    report = reconcile_metrics_with_xbrl(
        [{"name": "Total Revenue", "value": 1_000_000_000.0, "unit": "USD"}],
        "MSFT",
        2025,
        reference=_reference(),
    )
    assert report["comparison_status"] == "NOT_AVAILABLE"
    assert report["source"] == "UNAVAILABLE"
    assert report["overall_accuracy_percentage"] is None
    item = report["items"][0]
    assert item["xbrl_value"] is None
    assert item["status"] == "NO_XBRL_REFERENCE"
    assert item["canonical_status"] == "UNAVAILABLE"
    assert "did not respond" in (report["unavailable_reason"] or "")


def test_company_name_mismatch_is_not_comparable(monkeypatch):
    _patch_payload(monkeypatch, _full_payload())
    report = reconcile_metrics_with_xbrl(
        [{"name": "Total Revenue", "value": 1_000_000_000.0, "unit": "USD"}],
        "MSFT",
        2025,
        reference=_reference(company_name="NORTHSTAR COMPONENTS LTD."),
    )
    assert report["comparison_status"] == "NAME_MISMATCH"
    assert report["overall_accuracy_percentage"] is None
    assert report["items"][0]["status"] == "NOT_COMPARABLE"
    assert report["items"][0]["canonical_status"] == "NOT_COMPARABLE"
    assert "does not match" in report["unavailable_reason"]


# --------------------------------------------------------------------------- #
# End-to-end API check with mocked SEC live payload
# --------------------------------------------------------------------------- #


def _make_pdf(lines):
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=letter)
    y = 760
    for line in lines:
        pdf.drawString(60, y, line)
        y -= 20
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def _auth_headers():
    email = f"xbrl-fix-{uuid.uuid4().hex[:10]}@test.local"
    register = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": PASSWORD,
            "full_name": "XBRL Regression Auditor",
        },
    )
    assert register.status_code == 201, register.text
    login = client.post(
        "/api/auth/login", json={"email": email, "password": PASSWORD}
    )
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_uploaded_pdf_reconciles_live_mocked_payload_and_stays_pending_review(
    monkeypatch,
):
    _patch_payload(monkeypatch, _full_payload())
    headers = _auth_headers()
    lines = [
        "Microsoft Corporation",
        "Ticker: MSFT",
        "CIK: 0000789019",
        "Form 10-K Annual Report",
        "Amounts in millions",
        "Fiscal year ended June 30, 2025",
        "Total revenue: $1,000",
        "Gross profit: $600",
        "Operating income: $420",
        "Net income: $320",
        "Total assets: $1,000",
        "Total liabilities: $600",
        "Total stockholders' equity: $400",
        "Earnings per share - diluted: $3.10",
        "Cash generated by operating activities: $350",
        "Free cash flow: $310",
    ]
    response = client.post(
        "/api/audit/upload-pdf",
        files={"file": ("msft-10k-2025.pdf", _make_pdf(lines), "application/pdf")},
        data={"filing_type": "10-K"},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    audit = response.json()
    assert audit["status"] == "PENDING_REVIEW"
    assert audit["requires_human_review"] is True
    identity = audit["document_identity"]
    assert identity["company_name"] == "Microsoft Corporation"
    assert identity["ticker"] == "MSFT"
    assert identity["cik"] == "0000789019"
    assert identity["comparison_allowed"] is True
    assert identity["reference_cik"] == "0000789019"

    report = client.get(
        f"/api/audit/{audit['id']}/xbrl-reconciliation", headers=headers
    )
    assert report.status_code == 200, report.text
    body = report.json()
    assert body["comparison_status"] == "AVAILABLE"
    assert body["verification_status"] == "VERIFIED"
    assert body["source"] == "SEC_EDGAR_LIVE"
    assert body["verified_company_name"] == "MICROSOFT CORP"
    assert body["verified_ticker"] == "MSFT"
    assert body["verified_cik"] == "0000789019"
    assert body["overall_accuracy_percentage"] == 100.0

    by_name = {item["metric_name"]: item for item in body["items"]}
    revenue = by_name["Total Revenue"]
    assert revenue["extracted_value"] == 1_000_000_000.0
    assert revenue["xbrl_value"] == 1_000_000_000.0
    assert revenue["concept"] == "RevenueFromContractWithCustomerExcludingAssessedTax"
    assert revenue["reporting_period"] == "2024-07-01 to 2025-06-30"
    assert revenue["currency"] == "USD"
    assert revenue["unit_label"] == "USD"
    assert revenue["canonical_status"] == "MATCH"
    assert revenue["explanation"]
    assert by_name["Free Cash Flow"]["concept"].startswith("Derived(")
    assert by_name["Free Cash Flow"]["canonical_status"] == "MATCH"

    # The audit is still pending human decision; nothing was auto-approved and
    # exports remain blocked until an explicit APPROVE.
    refreshed = client.get(f"/api/audit/{audit['id']}", headers=headers).json()
    assert refreshed["status"] == "PENDING_REVIEW"
    export = client.get(f"/api/audit/{audit['id']}/export/pdf", headers=headers)
    assert export.status_code == 409


# --------------------------------------------------------------------------- #
# Genuine filing presentation differences
# --------------------------------------------------------------------------- #


def test_negative_presented_interest_expense_matches_positive_xbrl_expense(
    monkeypatch,
):
    _patch_payload(monkeypatch, _full_payload())
    m = 1_000_000.0
    report = reconcile_metrics_with_xbrl(
        [{"name": "Interest Expense", "value": -20 * m, "unit": "USD"}],
        "MSFT",
        2025,
        reference=_reference(),
    )
    item = report["items"][0]
    assert item["status"] == "EXACT_MATCH"
    assert item["canonical_status"] == "MATCH"
    assert item["sign_normalised"] is True
    assert "sign" in item["explanation"].lower()
    assert report["overall_accuracy_percentage"] == 100.0


def test_consolidated_profit_loss_preferred_over_parent_net_income(monkeypatch):
    payload = _full_payload()
    us_gaap = payload["facts"]["us-gaap"]
    # Tesla-style tagging: parent-attributable NetIncomeLoss differs from
    # consolidated ProfitLoss by the noncontrolling interest.
    us_gaap["NetIncomeLoss"] = _usd_annual(314_000_000.0)
    us_gaap["ProfitLoss"] = _usd_annual(320_000_000.0)
    _patch_payload(monkeypatch, payload)

    report = reconcile_metrics_with_xbrl(
        [{"name": "Net Income", "value": 320_000_000.0, "unit": "USD"}],
        "MSFT",
        2025,
        reference=_reference(),
    )
    item = report["items"][0]
    assert item["status"] == "EXACT_MATCH"
    assert item["concept"] == "ProfitLoss"
    assert item["xbrl_value"] == 320_000_000.0


def test_ppe_finance_lease_combined_concept_is_a_fallback(monkeypatch):
    payload = _full_payload()
    us_gaap = payload["facts"]["us-gaap"]
    del us_gaap["PropertyPlantAndEquipmentNet"]
    us_gaap[
        "PropertyPlantAndEquipmentAndFinanceLeaseRightOfUseAsset"
        "AfterAccumulatedDepreciationAndAmortization"
    ] = _usd_instant(500_000_000.0)
    _patch_payload(monkeypatch, payload)

    report = reconcile_metrics_with_xbrl(
        [
            {
                "name": "Property Plant and Equipment",
                "value": 500_000_000.0,
                "unit": "USD",
            }
        ],
        "MSFT",
        2025,
        reference=_reference(),
    )
    item = report["items"][0]
    assert item["status"] == "EXACT_MATCH"
    assert item["concept"] == (
        "PropertyPlantAndEquipmentAndFinanceLeaseRightOfUseAsset"
        "AfterAccumulatedDepreciationAndAmortization"
    )
