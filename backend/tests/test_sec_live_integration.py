"""
Genuine live SEC EDGAR integration test.

This test is intentionally skipped by default so the normal automated suite
stays deterministic, fast, and offline. It only talks to the real SEC EDGAR
Company Facts API when explicitly requested:

    $env:RUN_LIVE_SEC_TESTS="1"
    python -m pytest backend/tests/test_sec_live_integration.py -q -s

Reference identities (ticker + CIK) are fixed. Financial facts are *not*
hardcoded: the latest annual reporting period and every fact value are read
from the live SEC response, then verified through the application service.
"""
import math
import os

import pytest

from app.services import xbrl_service

pytestmark = [
    pytest.mark.live_sec,
    pytest.mark.skipif(
        os.environ.get("RUN_LIVE_SEC_TESTS") != "1",
        reason=(
            "Genuine live SEC EDGAR test is opt-in; set RUN_LIVE_SEC_TESTS=1 "
            "with network access to run it."
        ),
    ),
]

#: Reference company identities only (no financial results).
REFERENCE_IDENTITIES = [
    ("AAPL", "0000320193"),
    ("MSFT", "0000789019"),
    ("NVDA", "0001045810"),
    ("TSLA", "0001318605"),
]

REQUIRED_ANNUAL_METRICS = {
    "Total Revenue",
    "Net Income",
    "Total Assets",
    "Total Liabilities",
    "Shareholders' Equity",
    "Operating Cash Flow",
}


def _annual_period_candidates(payload):
    """Derives candidate 10-K period ends from the live SEC payload, newest first."""
    from datetime import date

    candidates = set()
    for taxonomy in (payload.get("facts") or {}).values():
        for concept in taxonomy.values():
            for items in (concept.get("units") or {}).values():
                for item in items or []:
                    form = str(item.get("form") or "").upper()
                    if form not in {"10-K", "10-K/A"}:
                        continue
                    end = str(item.get("end") or "")
                    if len(end) != 10:
                        continue
                    try:
                        start = str(item.get("start") or "")
                        if start:
                            # Keep annual-duration facts, not quarterly ones
                            # occasionally tagged inside a 10-K.
                            y1, m1, d1 = (int(p) for p in start.split("-"))
                            y2, m2, d2 = (int(p) for p in end.split("-"))
                            span = (
                                date(y2, m2, d2) - date(y1, m1, d1)
                            ).days
                            if not 330 <= span <= 400:
                                continue
                        else:
                            date.fromisoformat(end)
                    except ValueError:
                        continue
                    candidates.add(end)
    return sorted(candidates, reverse=True)


@pytest.mark.parametrize("ticker,cik", REFERENCE_IDENTITIES)
def test_live_sec_company_facts_verifies_identity_and_reconciles(ticker, cik):
    payload, fetch_error = xbrl_service._fetch_company_facts_payload(cik)
    assert fetch_error is None, (
        f"Live SEC Company Facts request failed for {ticker}/CIK {cik}: "
        f"{fetch_error}"
    )
    assert isinstance(payload, dict) and payload.get("facts"), (
        f"SEC returned no Company Facts payload for {ticker}/CIK {cik}."
    )

    # The live SEC entity identity must match the requested reference CIK.
    assert int(payload.get("cik") or 0) == int(cik)
    official_name = payload.get("entityName")
    assert official_name, "SEC payload did not include an official entity name."

    candidates = _annual_period_candidates(payload)
    assert candidates, (
        f"Could not derive any annual 10-K period for {ticker} from live facts."
    )

    # Pick the latest live 10-K period that actually resolves the full set of
    # required annual metrics. Some 10-K payloads contain non-fiscal-year
    # instant dates (for example subsequent-event or maturity dates), so the
    # candidate period ends are tried newest-first rather than assuming the
    # maximum date is a fiscal year end.
    chosen = None
    rejected = []
    for period_end in candidates[:10]:
        year = int(period_end[:4])
        details, source, reason, metadata = (
            xbrl_service.get_verified_xbrl_fact_details(
                ticker,
                year,
                period_end=period_end,
                document_company_name=official_name,
                cik=cik,
                period_type="annual",
                period_months=12,
            )
        )
        if (
            source == "SEC_EDGAR_LIVE"
            and reason is None
            and metadata.get("verification_status") == "VERIFIED"
            and REQUIRED_ANNUAL_METRICS <= set(details)
        ):
            chosen = (year, period_end, details, source, reason, metadata)
            break
        rejected.append((period_end, source, reason))

    assert chosen is not None, (
        f"No live annual SEC period for {ticker} resolved all required metrics. "
        f"Tried: {rejected[:10]}"
    )
    year, period_end, details, source, reason, metadata = chosen
    assert reason is None, reason
    assert source == "SEC_EDGAR_LIVE", (
        f"Expected live SEC data for {ticker}; got {source}. "
        "The live integration test never accepts cached/curated fallback."
    )
    assert metadata.get("verification_status") == "VERIFIED"
    assert metadata.get("cik") == cik
    assert metadata.get("ticker") == ticker
    assert metadata.get("entity_name") == official_name
    assert metadata.get("period_end") == period_end
    assert metadata.get("period_type") == "annual"
    assert metadata.get("live_fetch_error") is None

    for metric_name, detail in details.items():
        value = detail.get("value")
        assert isinstance(value, (int, float)) and math.isfinite(value), (
            f"{ticker} {metric_name} has a non-numeric SEC value: {value!r}"
        )
        assert detail.get("concept"), f"{ticker} {metric_name} has no concept."
        assert detail.get("unit"), f"{ticker} {metric_name} has no unit."
        assert detail.get("period_end") == period_end, (
            f"{ticker} {metric_name} ended {detail.get('period_end')}, "
            f"expected the live annual period end {period_end}."
        )
        if metric_name in {"Basic EPS", "Diluted EPS", "Dividends per Share"}:
            assert detail.get("unit") == "USD/shares", (
                f"{ticker} {metric_name} unit was {detail.get('unit')}."
            )
        elif metric_name in {
            "Basic Shares Outstanding",
            "Diluted Shares Outstanding",
        }:
            assert detail.get("unit") == "shares", (
                f"{ticker} {metric_name} unit was {detail.get('unit')}."
            )
        else:
            assert detail.get("unit") == "USD", (
                f"{ticker} {metric_name} unit was {detail.get('unit')}."
            )

    # Reconcile a matching and a deliberately wrong revenue value using the
    # live-fetched fact, proving the full comparison path works live without
    # hardcoding any financial result in the test.
    revenue = details["Total Revenue"]
    reference = {
        "comparison_allowed": True,
        "reason": None,
        "ticker": ticker,
        "year": year,
        "source": "DOCUMENT_CIK",
        "cik": cik,
        "verified_company_name": official_name,
        "company_name": official_name,
        "period_end": period_end,
        "period_type": "annual",
        "period_months": 12,
        "currency": "USD",
    }
    matching_report = xbrl_service.reconcile_metrics_with_xbrl(
        [
            {
                "name": "Total Revenue",
                "value": revenue["value"],
                "unit": "USD",
            }
        ],
        ticker,
        year,
        reference=reference,
    )
    assert matching_report["source"] == "SEC_EDGAR_LIVE"
    assert matching_report["comparison_status"] == "AVAILABLE"
    assert matching_report["verified_company_name"] == official_name
    assert matching_report["verified_ticker"] == ticker
    assert matching_report["verified_cik"] == cik
    assert matching_report["overall_accuracy_percentage"] == 100.0
    item = matching_report["items"][0]
    assert item["status"] == "EXACT_MATCH"
    assert item["canonical_status"] == "MATCH"
    assert item["concept"] == revenue["concept"]
    assert (
        item["reporting_period"]
        == f"{revenue['start']} to {revenue['period_end']}"
    )
    assert item["fact_source"] == "SEC_EDGAR_LIVE"

    wrong_report = xbrl_service.reconcile_metrics_with_xbrl(
        [
            {
                "name": "Total Revenue",
                "value": revenue["value"] * 1.5,
                "unit": "USD",
            }
        ],
        ticker,
        year,
        reference=reference,
    )
    assert wrong_report["comparison_status"] == "AVAILABLE"
    wrong_item = wrong_report["items"][0]
    assert wrong_item["status"] == "DISCREPANCY"
    assert wrong_item["canonical_status"] == "MISMATCH"
    assert wrong_report["overall_accuracy_percentage"] is not None
    assert wrong_report["overall_accuracy_percentage"] < 100.0
