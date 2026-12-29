"""Phase 4 tests: SEC EDGAR XBRL retrieval, parsing, and reconciliation."""
import httpx
import pytest

from app.services import xbrl_service
from app.services.xbrl_service import (
    _annual_fact_for_concept,
    _fetch_live_facts,
    _parse_sec_facts,
    fetch_xbrl_company_facts,
    get_xbrl_facts,
    reconcile_metrics_with_xbrl,
    resolve_cik,
)


class _FakeResponse:
    def __init__(self, status_code, payload=None):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        if self._payload is None:
            raise ValueError("not json")
        return self._payload


class _FakeClient:
    status_code = 200
    payload = None
    error = None

    def __init__(self, *args, **kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def get(self, url):
        if self.error is not None:
            raise self.error
        return _FakeResponse(self.status_code, self.payload)


def _install_client(monkeypatch, status_code=200, payload=None, error=None):
    class Client(_FakeClient):
        pass

    Client.status_code = status_code
    Client.payload = payload
    Client.error = error
    monkeypatch.setattr(xbrl_service.httpx, "Client", Client)


SAMPLE_FACTS = {
    "facts": {
        "us-gaap": {
            "Revenues": {
                "units": {
                    "USD": [
                        {
                            "form": "10-K",
                            "start": "2022-10-01",
                            "end": "2023-09-30",
                            "filed": "2023-11-02",
                            "val": 1000,
                        },
                        {
                            "form": "10-K",
                            "start": "2021-10-01",
                            "end": "2022-09-30",
                            "filed": "2022-11-01",
                            "val": 900,
                        },
                        {
                            "form": "10-Q",
                            "start": "2023-04-01",
                            "end": "2023-06-30",
                            "filed": "2023-08-01",
                            "val": 250,
                        },
                    ]
                }
            },
            "Assets": {
                "units": {
                    "USD": [
                        {
                            "form": "10-K",
                            "end": "2023-09-30",
                            "filed": "2023-11-02",
                            "val": 5000,
                        }
                    ]
                }
            },
            "CashAndCashEquivalentsAtCarryingValue": {
                "units": {
                    "USD": [
                        {
                            "form": "10-K",
                            "end": "2023-09-30",
                            "filed": "2023-11-02",
                            "val": 750,
                        }
                    ]
                }
            },
            "EarningsPerShareDiluted": {
                "units": {
                    "USD/shares": [
                        {
                            "form": "10-K",
                            "start": "2022-10-01",
                            "end": "2023-09-30",
                            "filed": "2023-11-02",
                            "val": 6.13,
                        }
                    ]
                }
            },
        }
    }
}


def test_resolve_cik_supports_ticker_and_numeric_cik():
    assert resolve_cik("AAPL") == "0000320193"
    assert resolve_cik("aapl") == "0000320193"
    assert resolve_cik("320193") == "0000320193"
    assert resolve_cik("ZZZZ") is None


def test_parse_sec_facts_matches_annual_period_and_units():
    facts = _parse_sec_facts(SAMPLE_FACTS, 2023)

    assert facts["Total Revenue"] == 1000.0
    assert facts["Total Assets"] == 5000.0
    assert facts["Cash and Cash Equivalents"] == 750.0
    assert facts["Diluted EPS"] == 6.13
    # Quarterly and prior-year facts must not be selected.
    assert facts["Total Revenue"] != 250.0
    assert facts["Total Revenue"] != 900.0


def test_annual_fact_prefers_latest_filing_for_same_period():
    us_gaap = {
        "Revenues": {
            "units": {
                "USD": [
                    {
                        "form": "10-K",
                        "end": "2023-09-30",
                        "filed": "2023-11-01",
                        "val": 1000,
                    },
                    {
                        "form": "10-K",
                        "end": "2023-09-30",
                        "filed": "2024-01-15",
                        "val": 1010,
                    },
                ]
            }
        }
    }
    value = _annual_fact_for_concept(us_gaap, "Revenues", 2023, "USD")
    assert value == 1010.0


def test_annual_fact_ignores_non_annual_forms():
    us_gaap = {
        "Assets": {
            "units": {
                "USD": [
                    {
                        "form": "10-Q",
                        "end": "2023-09-30",
                        "filed": "2023-11-01",
                        "val": 1,
                    }
                ]
            }
        }
    }
    assert _annual_fact_for_concept(us_gaap, "Assets", 2023, "USD") is None


def test_live_fetch_handles_rate_limit(monkeypatch):
    _install_client(monkeypatch, status_code=429)
    facts, reason = _fetch_live_facts("0000320193", 2023)
    assert facts == {}
    assert "rate limit" in reason.lower()


def test_live_fetch_handles_timeout(monkeypatch):
    _install_client(monkeypatch, error=httpx.TimeoutException("timed out"))
    facts, reason = _fetch_live_facts("0000320193", 2023)
    assert facts == {}
    assert "did not respond" in reason.lower()


def test_live_fetch_handles_server_error(monkeypatch):
    _install_client(monkeypatch, status_code=500)
    facts, reason = _fetch_live_facts("0000320193", 2023)
    assert facts == {}
    assert "http 500" in reason.lower()


def test_live_fetch_returns_parsed_facts(monkeypatch):
    _install_client(monkeypatch, status_code=200, payload=SAMPLE_FACTS)
    facts, reason = _fetch_live_facts("0000320193", 2023)
    assert reason is None
    assert facts["Total Revenue"] == 1000.0
    assert facts["Diluted EPS"] == 6.13


def test_unknown_ticker_never_returns_fabricated_facts():
    facts, source, reason = get_xbrl_facts("ZZZZ", 2023)
    assert facts == {}
    assert source == "UNAVAILABLE"
    assert reason
    assert fetch_xbrl_company_facts("ZZZZ", 2023) == {}


def test_reconciliation_without_data_has_no_accuracy_score():
    report = reconcile_metrics_with_xbrl(
        [{"name": "Total Revenue", "value": 1000.0}], "ZZZZ", 2023
    )
    assert report["overall_accuracy_percentage"] is None
    assert report["matched_metrics_count"] == 0
    assert report["total_metrics_compared"] == 0
    assert report["data_available"] is False
    assert report["source"] == "UNAVAILABLE"
    assert report["unavailable_reason"]
    assert report["items"][0]["status"] == "NO_XBRL_REFERENCE"
    assert report["items"][0]["xbrl_value"] is None


def test_reconciliation_reports_percentage_and_compatibility_aliases():
    extracted = [
        {"name": "Total Revenue", "value": 574_785_000_000.0 * 1.01},
        {"name": "Total Assets", "value": 527_854_000_000.0},
    ]
    report = reconcile_metrics_with_xbrl(extracted, "AMZN", 2023)

    assert report["matched_metrics_count"] == 2
    assert report["total_metrics_compared"] == 2
    assert report["items"] == report["itemized_reconciliation"]
    assert report["overall_accuracy_percentage"] == 97.5
    revenue_item = report["items"][0]
    assert revenue_item["percentage_diff"] == 1.0
    assert revenue_item["variance_percentage"] == 1.0
    assert revenue_item["status"] == "WITHIN_TOLERANCE"
    assert revenue_item["verified"] is True


def test_unmatched_metric_is_explicitly_marked():
    report = reconcile_metrics_with_xbrl(
        [{"name": "Other Unmapped Metric", "value": 1.0}], "AAPL", 2023
    )
    item = report["items"][0]
    assert item["status"] == "NO_XBRL_REFERENCE"
    assert item["verified"] is False
    assert item["xbrl_value"] is None
