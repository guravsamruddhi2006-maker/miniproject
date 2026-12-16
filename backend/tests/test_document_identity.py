"""Unit tests for document-derived company and reporting identity."""
from app.services.document_identity import (
    build_reference,
    extract_document_identity,
    match_company_to_ticker,
    normalise_company_name,
    storage_ticker,
)

NORTHSTAR_TEXT = """NORTHSTAR COMPONENTS LTD.
Reporting period: Year ended December 31, 2025
Entity ID: NSC-TEST-025
Currency: USD
Total net sales: $12,500,000
Net income: $1,500,000
"""

APPLE_TEXT = """Apple Inc. Form 10-K Annual Report (Consolidated)
Amounts in millions
Fiscal year ended September 30, 2023
Total net sales: $383,285
"""


def test_extracts_northstar_company_entity_period_and_currency():
    identity = extract_document_identity(NORTHSTAR_TEXT)

    assert identity["company_name"] == "NORTHSTAR COMPONENTS LTD."
    assert identity["entity_id"] == "NSC-TEST-025"
    assert identity["cik"] is None
    assert identity["ticker"] is None
    assert identity["reporting_year"] == 2025
    assert identity["period_end"] == "2025-12-31"
    assert identity["period_end_raw"] == "December 31, 2025"
    assert identity["currency"] == "USD"


def test_unknown_company_is_not_comparable():
    identity = extract_document_identity(NORTHSTAR_TEXT)
    reference = build_reference(identity)

    assert reference["comparison_allowed"] is False
    assert reference["ticker"] is None
    assert reference["year"] == 2025
    assert "No SEC ticker" in reference["reason"]


def test_known_company_name_resolves_to_ticker():
    assert normalise_company_name("Apple Inc.") == "apple"
    assert match_company_to_ticker("Apple Inc.") == "AAPL"
    assert match_company_to_ticker("Microsoft Corporation") == "MSFT"
    assert match_company_to_ticker("Northstar Components Ltd.") is None

    identity = extract_document_identity(APPLE_TEXT)
    reference = build_reference(identity)

    assert reference["comparison_allowed"] is True
    assert reference["ticker"] == "AAPL"
    assert reference["year"] == 2023
    assert reference["source"] == "COMPANY_NAME_MATCH"


def test_company_name_contradicting_stated_ticker_is_rejected():
    text = """NORTHSTAR COMPONENTS LTD.
Ticker: AAPL
Fiscal year ended December 31, 2025
Currency: USD
Total net sales: $12,500,000
"""
    identity = extract_document_identity(text)
    reference = build_reference(identity)

    assert identity["ticker"] == "AAPL"
    assert reference["comparison_allowed"] is False
    assert "could not be verified" in reference["reason"]


def test_explicit_cik_for_known_company_is_accepted():
    text = """Apple Inc.
CIK: 0000320193
Fiscal year ended September 30, 2023
Currency: USD
Total net sales: $383,285
"""
    identity = extract_document_identity(text)
    reference = build_reference(identity)

    assert identity["cik"] == "0000320193"
    assert reference["comparison_allowed"] is True
    assert reference["ticker"] == "AAPL"
    assert reference["source"] == "DOCUMENT_CIK"


def test_company_name_contradicting_stated_cik_is_rejected():
    text = """NORTHSTAR COMPONENTS LTD.
CIK: 0000320193
Fiscal year ended September 30, 2023
Currency: USD
Total net sales: $383,285
"""
    identity = extract_document_identity(text)
    reference = build_reference(identity)

    assert identity["cik"] == "0000320193"
    assert reference["comparison_allowed"] is False
    assert "could not be verified" in reference["reason"]


def test_unknown_cik_is_allowed_for_sec_registrant_verification():
    text = """COCA COLA CO
CIK: 0000021344
Fiscal year ended December 31, 2023
Currency: USD
Total net sales: $45,754
"""
    identity = extract_document_identity(text)
    reference = build_reference(identity)

    assert identity["cik"] == "0000021344"
    assert reference["comparison_allowed"] is True
    assert reference["cik"] == "0000021344"
    assert reference["source"] == "DOCUMENT_CIK"


def test_missing_reporting_year_is_rejected():
    text = """Apple Inc.
Currency: USD
Total net sales: $383,285
"""
    identity = extract_document_identity(text)
    reference = build_reference(identity)

    assert identity["reporting_year"] is None
    assert reference["comparison_allowed"] is False
    assert "reporting year" in reference["reason"]


def test_non_usd_currency_is_rejected():
    text = """Apple Inc.
Fiscal year ended September 30, 2023
Currency: EUR
Total net sales: 383,285
"""
    identity = extract_document_identity(text)
    reference = build_reference(identity)

    assert identity["currency"] == "EUR"
    assert reference["comparison_allowed"] is False
    assert "EUR" in reference["reason"]


def test_storage_ticker_uses_document_identity_when_unverified():
    northstar = extract_document_identity(NORTHSTAR_TEXT)
    assert storage_ticker(northstar, build_reference(northstar)) == "NSC-TEST-025"

    unknown = extract_document_identity(
        "ACME WIDGETS LLC\nYear ended December 31, 2024\nCurrency: USD\n"
    )
    assert storage_ticker(unknown, build_reference(unknown)) == "ACME-WIDGETS-LLC"

    empty = extract_document_identity("")
    assert storage_ticker(empty, build_reference(empty)) == "UNRESOLVED"
