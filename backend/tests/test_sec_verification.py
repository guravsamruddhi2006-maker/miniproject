"""
SEC EDGAR verification and XBRL reconciliation tests.

These tests use mocked SEC company-facts payloads so they are deterministic and
never make network calls. A separate live-integration check is performed
manually against data.sec.gov.

Coverage:
* CIK normalisation and CIK-first identity (valid, invalid, missing ticker).
* Registrant-name verification and company-name mismatch.
* Retrieval success, HTTP 404, HTTP 429, timeout, malformed payload.
* Annual duration facts, instant balance-sheet facts, alternative concepts.
* Wrong period, wrong currency, unit scaling, zero reference, missing concept.
* Actual variance and overall accuracy aggregation.
* Regressions: Direct EDGAR workflow, no default ticker, fictional company.
"""
import httpx
import pytest

from app.services import xbrl_service
from app.services.xbrl_service import (
    clear_sec_facts_cache,
    get_verified_xbrl_fact_details,
    normalise_cik,
    reconcile_metrics_with_xbrl,
    registrant_names_match,
    resolve_cik,
)


@pytest.fixture(autouse=True)
def _clean_cache(monkeypatch):
    clear_sec_facts_cache()
    # Keep failure-path tests fast: one attempt, no sleeping.
    monkeypatch.setattr(xbrl_service, "SEC_MAX_ATTEMPTS", 1)
    monkeypatch.setattr(xbrl_service, "SEC_RETRY_BACKOFF_SECONDS", 0.0)
    yield
    clear_sec_facts_cache()


def _annual(value, end="2025-06-30", start="2024-07-01", **kwargs):
    entry = {
        "form": "10-K",
        "start": start,
        "end": end,
        "filed": kwargs.get("filed", "2025-07-30"),
        "val": value,
        "fy": kwargs.get("fy", 2025),
        "fp": kwargs.get("fp", "FY"),
        "accn": kwargs.get("accn", "0000950170-25-000001"),
    }
    return entry


def _instant(value, end="2025-06-30", **kwargs):
    return {
        "form": "10-K",
        "end": end,
        "filed": kwargs.get("filed", "2025-07-30"),
        "val": value,
        "fy": kwargs.get("fy", 2025),
        "fp": kwargs.get("fp", "FY"),
        "accn": kwargs.get("accn", "0000950170-25-000001"),
    }


MICROSOFT_PAYLOAD = {
    "cik": 789019,
    "entityName": "MICROSOFT CORP",
    "facts": {
        "us-gaap": {
            "RevenueFromContractWithCustomerExcludingAssessedTax": {
                "units": {"USD": [_annual(281_724_000_000)]}
            },
            "NetIncomeLoss": {
                "units": {"USD": [_annual(101_832_000_000)]}
            },
            "NetCashProvidedByUsedInOperatingActivities": {
                "units": {"USD": [_annual(136_162_000_000)]}
            },
            "Assets": {
                "units": {"USD": [_instant(619_003_000_000)]}
            },
            "Liabilities": {
                "units": {"USD": [_instant(300_000_000_000)]}
            },
            "StockholdersEquity": {
                "units": {"USD": [_instant(319_003_000_000)]}
            },
            "CashAndCashEquivalentsAtCarryingValue": {
                "units": {"USD": [_instant(94_558_000_000)]}
            },
            "GrossProfit": {
                "units": {"USD": [_annual(193_896_000_000)]}
            },
            "OperatingIncomeLoss": {
                "units": {"USD": [_annual(128_528_000_000)]}
            },
            "EarningsPerShareDiluted": {
                "units": {"USD/shares": [_annual(13.64)]}
            },
        }
    },
}


def _reference(period_end="2025-06-30", **overrides):
    reference = {
        "comparison_allowed": True,
        "reason": None,
        "ticker": "MSFT",
        "year": 2025,
        "source": "DOCUMENT_CIK",
        "cik": "0000789019",
        "verified_company_name": "Microsoft Corporation",
        "company_name": "MICROSOFT CORPORATION",
        "period_end": period_end,
        "currency": "USD",
    }
    reference.update(overrides)
    return reference


def _patch_payload(monkeypatch, payload=MICROSOFT_PAYLOAD):
    monkeypatch.setattr(
        xbrl_service,
        "_fetch_company_facts_payload",
        lambda cik: (payload, None),
    )


class _FakeResponse:
    def __init__(self, status_code, payload=None, headers=None):
        self.status_code = status_code
        self._payload = payload
        self.headers = headers or {}

    def json(self):
        if self._payload is None:
            raise ValueError("not json")
        return self._payload


def _install_client(monkeypatch, *, status_code=200, payload=None, error=None):
    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url):
            if error is not None:
                raise error
            return _FakeResponse(status_code, payload)

    monkeypatch.setattr(xbrl_service.httpx, "Client", FakeClient)


# --------------------------------------------------------------------------- #
# Identity verification
# --------------------------------------------------------------------------- #

def test_microsoft_cik_is_normalised_to_ten_digits():
    assert normalise_cik("789019") == "0000789019"
    assert normalise_cik("0000789019") == "0000789019"
    assert normalise_cik("CIK0000789019") == "0000789019"
    assert resolve_cik("CIK0000789019") == "0000789019"
    assert resolve_cik("MSFT") == "0000789019"


def test_invalid_or_non_numeric_cik_is_rejected():
    assert normalise_cik("not-a-cik") is None
    assert normalise_cik("NSC-TEST-025") is None
    assert normalise_cik("12345678901") is None
    assert resolve_cik("NSC-TEST-025") is None


def test_registrant_name_variants_match_but_different_companies_do_not():
    assert registrant_names_match("MICROSOFT CORPORATION", "MICROSOFT CORP")
    assert registrant_names_match("Apple Inc.", "Apple Inc.")
    assert not registrant_names_match(
        "NORTHSTAR COMPONENTS LTD.", "MICROSOFT CORP"
    )
    assert not registrant_names_match("", "MICROSOFT CORP")


def test_valid_microsoft_cik_verifies_registrant_and_period(monkeypatch):
    _patch_payload(monkeypatch)

    details, source, reason, metadata = get_verified_xbrl_fact_details(
        "",
        2025,
        period_end="2025-06-30",
        document_company_name="MICROSOFT CORPORATION",
        cik="0000789019",
    )

    assert reason is None
    assert source == "SEC_EDGAR_LIVE"
    assert metadata["verification_status"] == "VERIFIED"
    assert metadata["cik"] == "0000789019"
    assert metadata["entity_name"] == "MICROSOFT CORP"
    assert details["Total Revenue"]["value"] == 281_724_000_000.0
    assert details["Total Revenue"]["fact_type"] == "duration"
    assert details["Total Assets"]["fact_type"] == "instant"
    assert details["Total Revenue"]["period_end"] == "2025-06-30"


def test_valid_cik_works_without_a_ticker(monkeypatch):
    _patch_payload(monkeypatch)
    details, source, reason, metadata = get_verified_xbrl_fact_details(
        "0000789019", 2025, cik="0000789019", period_end="2025-06-30"
    )
    assert reason is None
    assert source == "SEC_EDGAR_LIVE"
    assert details
    # No ticker is required when a valid CIK identifies the registrant.
    assert metadata["cik"] == "0000789019"


def test_company_name_mismatch_is_not_verified(monkeypatch):
    _patch_payload(monkeypatch)
    details, source, reason, metadata = get_verified_xbrl_fact_details(
        "0000789019",
        2025,
        period_end="2025-06-30",
        document_company_name="NORTHSTAR COMPONENTS LTD.",
        cik="0000789019",
    )
    assert details == {}
    assert source == "UNAVAILABLE"
    assert metadata["verification_status"] == "NAME_MISMATCH"
    assert "does not match" in reason


def test_invalid_cik_never_returns_fabricated_facts():
    details, source, reason, metadata = get_verified_xbrl_fact_details(
        "ZZZZ", 2025
    )
    assert details == {}
    assert source == "UNAVAILABLE"
    assert metadata["verification_status"] == "UNAVAILABLE"
    assert reason


# --------------------------------------------------------------------------- #
# SEC retrieval failure handling
# --------------------------------------------------------------------------- #

def test_sec_http_404_is_reported(monkeypatch):
    _install_client(monkeypatch, status_code=404)
    payload, reason = xbrl_service._fetch_company_facts_payload("0000789019")
    assert payload is None
    assert "404" in reason


def test_sec_http_429_is_reported(monkeypatch):
    _install_client(monkeypatch, status_code=429)
    payload, reason = xbrl_service._fetch_company_facts_payload("0000789019")
    assert payload is None
    assert "rate limit" in reason.lower()


def test_sec_timeout_is_reported(monkeypatch):
    _install_client(monkeypatch, error=httpx.TimeoutException("timed out"))
    payload, reason = xbrl_service._fetch_company_facts_payload("0000789019")
    assert payload is None
    assert "did not respond" in reason.lower()


def test_sec_malformed_response_is_reported(monkeypatch):
    _install_client(
        monkeypatch,
        status_code=200,
        payload={"unexpected": "shape"},
    )
    payload, reason = xbrl_service._fetch_company_facts_payload("0000789019")
    assert payload is None
    assert "malformed" in reason.lower()


def test_sec_success_is_cached(monkeypatch):
    calls = []

    def fake_get(url):
        calls.append(url)
        return _FakeResponse(200, MICROSOFT_PAYLOAD)

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url):
            return fake_get(url)

    monkeypatch.setattr(xbrl_service.httpx, "Client", FakeClient)
    first, reason = xbrl_service._fetch_company_facts_payload("0000789019")
    second, _ = xbrl_service._fetch_company_facts_payload("0000789019")
    assert reason is None
    assert first is second
    assert len(calls) == 1


# --------------------------------------------------------------------------- #
# XBRL mapping and reconciliation
# --------------------------------------------------------------------------- #

def _msft_metrics():
    return [
        {"name": "Total Revenue", "value": 281_724_000_000.0, "unit": "USD"},
        {"name": "Net Income", "value": 101_832_000_000.0, "unit": "USD"},
        {"name": "Total Assets", "value": 619_003_000_000.0, "unit": "USD"},
        {"name": "Cash and Cash Equivalents", "value": 94_558_000_000.0, "unit": "USD"},
    ]


def test_annual_duration_and_instant_balance_facts_are_matched(monkeypatch):
    _patch_payload(monkeypatch)
    report = reconcile_metrics_with_xbrl(
        _msft_metrics(), "MSFT", 2025, reference=_reference()
    )

    assert report["comparison_status"] == "AVAILABLE"
    assert report["verification_status"] == "VERIFIED"
    assert report["reference_cik"] == "0000789019"
    assert report["reference_company_official"] == "MICROSOFT CORP"
    assert report["reference_period_end"] == "2025-06-30"
    assert report["source"] == "SEC_EDGAR_LIVE"
    assert report["overall_accuracy_percentage"] == 100.0
    assert report["accuracy_method"] == "mean_of_per_metric_scores_v1"

    by_name = {item["metric_name"]: item for item in report["items"]}
    assert by_name["Total Revenue"]["fact_type"] == "duration"
    assert by_name["Total Revenue"]["start_date"] == "2024-07-01"
    assert by_name["Total Revenue"]["end_date"] == "2025-06-30"
    assert by_name["Total Revenue"]["fiscal_year"] == 2025
    assert by_name["Total Revenue"]["fiscal_period"] == "FY"
    assert by_name["Total Revenue"]["filing_form"] == "10-K"
    assert by_name["Total Revenue"]["accession_number"]
    assert by_name["Total Assets"]["fact_type"] == "instant"
    assert by_name["Total Assets"]["start_date"] is None


def test_wrong_fiscal_period_is_blocked(monkeypatch):
    _patch_payload(monkeypatch)
    report = reconcile_metrics_with_xbrl(
        _msft_metrics(),
        "MSFT",
        2025,
        reference=_reference(period_end="2024-06-30"),
    )
    assert report["overall_accuracy_percentage"] is None
    assert report["comparison_status"] == "PERIOD_MISMATCH"
    assert report["verification_status"] == "NOT_COMPARABLE"
    assert all(item["status"] == "NO_XBRL_REFERENCE" for item in report["items"])


def test_wrong_currency_is_blocked(monkeypatch):
    _patch_payload(monkeypatch)
    metrics = [
        {"name": "Total Revenue", "value": 281_724.0, "unit": "EUR"},
    ]
    report = reconcile_metrics_with_xbrl(
        metrics, "MSFT", 2025, reference=_reference()
    )
    assert report["overall_accuracy_percentage"] is None
    item = report["items"][0]
    assert item["status"] == "NOT_COMPARABLE"
    assert "unit" in item["reason"].lower()
    assert item["percentage_diff"] is None


def test_missing_xbrl_concept_is_explicit(monkeypatch):
    _patch_payload(monkeypatch)
    report = reconcile_metrics_with_xbrl(
        [{"name": "Other Unmapped Metric", "value": 1.0, "unit": "USD"}],
        "MSFT",
        2025,
        reference=_reference(),
    )
    item = report["items"][0]
    assert item["status"] == "NO_XBRL_REFERENCE"
    assert item["xbrl_value"] is None
    assert item["comparable"] is False
    assert report["overall_accuracy_percentage"] is None


def test_alternative_revenue_concept_is_selected(monkeypatch):
    payload = {
        "cik": 789019,
        "entityName": "MICROSOFT CORP",
        "facts": {
            "us-gaap": {
                "SalesRevenueNet": {
                    "units": {"USD": [_annual(1_000_000_000)]}
                }
            }
        },
    }
    _patch_payload(monkeypatch, payload)
    report = reconcile_metrics_with_xbrl(
        [{"name": "Total Revenue", "value": 1_000_000_000.0, "unit": "USD"}],
        "MSFT",
        2025,
        reference=_reference(),
    )
    item = report["items"][0]
    assert item["concept"] == "SalesRevenueNet"
    assert item["status"] == "EXACT_MATCH"


def test_unit_scaling_mismatch_is_not_scored(monkeypatch):
    _patch_payload(monkeypatch)
    report = reconcile_metrics_with_xbrl(
        [{"name": "Total Revenue", "value": 281_724.0, "unit": "USD"}],
        "MSFT",
        2025,
        reference=_reference(),
    )
    item = report["items"][0]
    assert item["status"] == "NOT_COMPARABLE"
    assert item["percentage_diff"] is None
    assert "scale" in item["reason"].lower()


def test_zero_reference_value_is_not_scored(monkeypatch):
    payload = {
        "cik": 789019,
        "entityName": "MICROSOFT CORP",
        "facts": {
            "us-gaap": {
                "RevenueFromContractWithCustomerExcludingAssessedTax": {
                    "units": {"USD": [_annual(0)]}
                }
            }
        },
    }
    _patch_payload(monkeypatch, payload)
    report = reconcile_metrics_with_xbrl(
        [{"name": "Total Revenue", "value": 10.0, "unit": "USD"}],
        "MSFT",
        2025,
        reference=_reference(),
    )
    item = report["items"][0]
    assert item["status"] == "NOT_COMPARABLE"
    assert item["percentage_diff"] is None
    assert "zero" in item["reason"].lower()


def test_actual_variance_is_calculated(monkeypatch):
    _patch_payload(monkeypatch)
    report = reconcile_metrics_with_xbrl(
        [{"name": "Total Revenue", "value": 284_541_240_000.0, "unit": "USD"}],
        "MSFT",
        2025,
        reference=_reference(),
    )
    item = report["items"][0]
    assert item["percentage_diff"] == 1.0
    assert item["variance_percentage"] == 1.0
    assert item["difference"] == 2_817_240_000.0
    assert item["status"] == "WITHIN_TOLERANCE"


def test_overall_accuracy_is_mean_of_comparable_metric_scores(monkeypatch):
    _patch_payload(monkeypatch)
    report = reconcile_metrics_with_xbrl(
        [
            # Exact match -> 100
            {"name": "Total Revenue", "value": 281_724_000_000.0, "unit": "USD"},
            # 1% variance -> 95
            {"name": "Net Income", "value": 102_850_320_000.0, "unit": "USD"},
        ],
        "MSFT",
        2025,
        reference=_reference(),
    )
    assert report["overall_accuracy_percentage"] == 97.5
    assert report["total_metrics_compared"] == 2
    assert [item["status"] for item in report["items"]] == [
        "EXACT_MATCH",
        "WITHIN_TOLERANCE",
    ]


# --------------------------------------------------------------------------- #
# Regression coverage
# --------------------------------------------------------------------------- #

def test_direct_edgar_workflow_still_uses_selected_ticker():
    report = reconcile_metrics_with_xbrl(
        [{"name": "Total Revenue", "value": 574_785_000_000.0}],
        "AMZN",
        2023,
    )
    assert report["comparison_status"] == "AVAILABLE"
    assert report["reference_ticker"] == "AMZN"
    assert report["overall_accuracy_percentage"] == 100.0


def test_unknown_company_never_falls_back_to_a_default_ticker(monkeypatch):
    _patch_payload(monkeypatch)
    reference = {
        "comparison_allowed": False,
        "reason": "No SEC ticker, CIK, or verified company name could be identified.",
        "ticker": None,
        "year": 2025,
        "source": "UNAVAILABLE",
        "cik": None,
        "verified_company_name": None,
        "company_name": "NORTHSTAR COMPONENTS LTD.",
        "period_end": "2025-12-31",
        "currency": "USD",
    }
    report = reconcile_metrics_with_xbrl(
        [{"name": "Total Revenue", "value": 12_500_000.0, "unit": "USD"}],
        "NSC-TEST-025",
        2025,
        reference=reference,
    )
    assert report["comparison_status"] == "NOT_COMPARABLE"
    assert report["overall_accuracy_percentage"] is None
    assert report["items"][0]["xbrl_value"] is None
    assert report["reference_cik"] is None


def test_sec_failure_does_not_claim_success(monkeypatch):
    monkeypatch.setattr(
        xbrl_service,
        "_fetch_company_facts_payload",
        lambda cik: (None, "SEC EDGAR rate limit reached (HTTP 429)."),
    )
    report = reconcile_metrics_with_xbrl(
        _msft_metrics(), "MSFT", 2025, reference=_reference()
    )
    assert report["comparison_status"] == "NOT_AVAILABLE"
    assert report["verification_status"] == "UNAVAILABLE"
    assert report["overall_accuracy_percentage"] is None
    assert report["data_available"] is False
    assert all(item["xbrl_value"] is None for item in report["items"])
