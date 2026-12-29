"""Regression tests for PDF extraction fixes found during extraction testing."""
import io
import os
import tempfile

from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from app.services.document_parser import extract_document


def _write_pdf(tmp_path, lines):
    path = os.path.join(tmp_path, "filing.pdf")
    pdf = canvas.Canvas(path, pagesize=letter)
    y = 760
    for line in lines:
        pdf.drawString(60, y, line)
        y -= 18
    pdf.showPage()
    pdf.save()
    return path


def _extract(tmp_path, lines, **kwargs):
    return extract_document(_write_pdf(tmp_path, lines), **kwargs)


def test_currency_code_scale_wording_scales_values_and_identity(tmp_path):
    doc = _extract(
        tmp_path,
        [
            "NORTHSTAR COMPONENTS LTD.",
            "USD thousands",
            "Year ended December 31, 2025",
            "Total revenue 12,500",
            "Total assets 8,500",
            "Earnings per share - diluted 1.25",
        ],
    )
    metrics = {m["name"]: m for m in doc["metrics"]}
    assert metrics["Total Revenue"]["value"] == 12_500_000.0
    assert metrics["Total Assets"]["value"] == 8_500_000.0
    # EPS is per share and must not be scaled.
    assert metrics["Diluted EPS"]["value"] == 1.25
    assert doc["identity"]["scale"] == "thousands"
    assert doc["identity"]["currency"] == "USD"


def test_prior_year_first_column_uses_reporting_year(tmp_path):
    doc = _extract(
        tmp_path,
        [
            "Apple Inc. Form 10-K Annual Report",
            "Amounts in millions",
            "Fiscal year ended September 30, 2023",
            "2022 2023",
            "Total net sales 394,328 383,285",
            "Net income 99,803 96,995",
            "Earnings per share - diluted 6.11 6.13",
        ],
    )
    metrics = {m["name"]: m for m in doc["metrics"]}
    assert metrics["Total Revenue"]["value"] == 383_285_000_000.0
    assert metrics["Net Income"]["value"] == 96_995_000_000.0
    assert metrics["Diluted EPS"]["value"] == 6.13


def test_eps_rows_under_earnings_per_share_heading(tmp_path):
    doc = _extract(
        tmp_path,
        [
            "Apple Inc. Form 10-K Annual Report",
            "Amounts in millions",
            "Fiscal year ended September 30, 2023",
            "Total net sales 383,285 394,328",
            "Net income 96,995 99,803",
            "Earnings per share:",
            "Basic 6.16 6.11",
            "Diluted 6.13 6.11",
        ],
    )
    metrics = {m["name"]: m for m in doc["metrics"]}
    assert metrics["Diluted EPS"]["value"] == 6.13


def test_combined_liabilities_and_equity_line_is_not_split(tmp_path):
    doc = _extract(
        tmp_path,
        [
            "ACME WIDGETS LLC",
            "Year ended December 31, 2024",
            "Currency: USD",
            "Amounts in millions",
            "Total assets 8,500",
            "Total liabilities and shareholders' equity 8,500",
        ],
    )
    names = {m["name"] for m in doc["metrics"]}
    assert names == {"Total Assets"}


def test_balance_sheet_cash_beats_cash_flow_movement_rows(tmp_path):
    doc = _extract(
        tmp_path,
        [
            "ACME WIDGETS LLC",
            "Year ended December 31, 2024",
            "Currency: USD",
            "Amounts in millions",
            "CONSOLIDATED STATEMENTS OF CASH FLOWS",
            "Cash and cash equivalents at beginning of year 900",
            "Net cash provided by operating activities 1,800",
            "Cash and cash equivalents at end of year 1,200",
            "CONSOLIDATED BALANCE SHEETS",
            "Cash and cash equivalents 1,250",
        ],
    )
    metrics = {m["name"]: m for m in doc["metrics"]}
    assert metrics["Cash and Cash Equivalents"]["value"] == 1_250_000_000.0
    assert metrics["Operating Cash Flow"]["value"] == 1_800_000_000.0


def test_narrative_sentence_does_not_override_statement_line(tmp_path):
    doc = _extract(
        tmp_path,
        [
            "Apple Inc. Form 10-K Annual Report (Consolidated)",
            "Amounts in millions",
            "Fiscal year ended September 30, 2023",
            "Management discussion: Total revenue increased 8% to $383.3 billion in fiscal 2023.",
            "CONSOLIDATED STATEMENTS OF OPERATIONS",
            "Total net sales 383,285 394,328",
        ],
    )
    metrics = {m["name"]: m for m in doc["metrics"]}
    assert metrics["Total Revenue"]["value"] == 383_285_000_000.0


def test_zero_operating_income_is_a_reported_value(tmp_path):
    doc = _extract(
        tmp_path,
        [
            "ACME WIDGETS LLC",
            "Year ended December 31, 2024",
            "Currency: USD",
            "Amounts in millions",
            "Total revenue 5,000",
            "Operating income 0",
            "Net income 100",
        ],
    )
    metrics = {m["name"]: m for m in doc["metrics"]}
    assert metrics["Operating Income"]["value"] == 0.0


def test_sec_cover_page_registrant_and_scale(tmp_path):
    doc = _extract(
        tmp_path,
        [
            "UNITED STATES SECURITIES AND EXCHANGE COMMISSION",
            "Washington, D.C. 20549",
            "FORM 10-K",
            "For the fiscal year ended September 30, 2023",
            "Commission File Number: 001-36743",
            "Apple Inc.",
            "(Exact name of registrant as specified in its charter)",
            "Trading symbol AAPL",
            "CONSOLIDATED STATEMENTS OF OPERATIONS",
            "(In millions, except number of shares which are reflected in thousands)",
            "Total net sales 383,285 394,328",
            "Net income 96,995 99,803",
        ],
    )
    assert doc["identity"]["company_name"] == "Apple Inc."
    assert doc["identity"]["scale"] == "millions"
    assert doc["identity"]["ticker"] == "AAPL"
    assert doc["identity"]["reporting_year"] == 2023


def test_label_and_value_on_adjacent_lines(tmp_path):
    doc = _extract(
        tmp_path,
        [
            "ACME WIDGETS LLC",
            "Year ended December 31, 2024",
            "Currency: USD",
            "Amounts in millions",
            "Total assets",
            "8,500",
            "Total liabilities",
            "4,500",
            "Total stockholders' equity",
            "4,000",
        ],
    )
    metrics = {m["name"]: m for m in doc["metrics"]}
    assert metrics["Total Assets"]["value"] == 8_500_000_000.0
    assert metrics["Total Liabilities"]["value"] == 4_500_000_000.0
    assert metrics["Shareholders' Equity"]["value"] == 4_000_000_000.0


def _write_pages(tmp_path, pages, filename="filing.pdf"):
    path = os.path.join(tmp_path, filename)
    pdf = canvas.Canvas(path, pagesize=letter)
    for lines in pages:
        y = 760
        for line in lines:
            pdf.drawString(60, y, line)
            y -= 18
        pdf.showPage()
    pdf.save()
    return path


def test_metrics_are_read_from_consolidated_statement_pages_not_mda(tmp_path):
    path = _write_pages(
        tmp_path,
        [
            [
                "NVIDIA CORPORATION",
                "FORM 10-K",
                "For the fiscal year ended January 25, 2026",
                "(In millions, except per share data)",
                "Management's discussion and analysis",
                "Total revenues increased to 111,111 in fiscal 2026.",
                "Net income was 22,222.",
            ],
            [
                "CONSOLIDATED STATEMENTS OF INCOME",
                "(In millions, except per share data)",
                "2026 2025",
                "Revenues 215,938 130,497",
                "Sales and marketing 3,000 2,500",
                "Income from operations 130,387 81,453",
                "Provision for (benefit from) income taxes 21,383 13,477",
                "Net income 120,067 72,880",
                "Net income per share:",
                "Basic 4.93 2.96",
                "Diluted 4.90 2.94",
            ],
        ],
    )
    doc = extract_document(path)
    metrics = {m["name"]: m for m in doc["metrics"]}

    assert metrics["Total Revenue"]["value"] == 215_938_000_000.0
    assert metrics["Selling and Marketing"]["value"] == 3_000_000_000.0
    assert metrics["Operating Income"]["value"] == 130_387_000_000.0
    assert metrics["Income Tax Expense"]["value"] == 21_383_000_000.0
    assert metrics["Net Income"]["value"] == 120_067_000_000.0
    assert metrics["Basic EPS"]["value"] == 4.93
    assert metrics["Diluted EPS"]["value"] == 4.90


def test_current_and_noncurrent_term_debt_sections_are_distinguished(tmp_path):
    doc = _extract(
        tmp_path,
        [
            "Apple Inc.",
            "FORM 10-K",
            "For the fiscal year ended September 26, 2026",
            "(In millions)",
            "CONSOLIDATED BALANCE SHEETS",
            "2026 2025",
            "Current liabilities:",
            "Term debt 9,906 10,912",
            "Non-current liabilities:",
            "Term debt 68,208 62,874",
            "Total shareholders\u2019 equity 112,093 73,733",
        ],
    )
    metrics = {m["name"]: m for m in doc["metrics"]}

    assert metrics["Long-Term Debt"]["value"] == 68_208_000_000.0
    assert metrics["Shareholders' Equity"]["value"] == 112_093_000_000.0


def test_debt_and_finance_leases_prefers_noncurrent_line(tmp_path):
    doc = _extract(
        tmp_path,
        [
            "Tesla, Inc.",
            "FORM 10-K",
            "For the fiscal year ended December 31, 2025",
            "(In millions)",
            "CONSOLIDATED BALANCE SHEETS",
            "2025 2024",
            "Current liabilities:",
            "Current portion of debt and finance leases 3,041 2,456",
            "Non-current liabilities:",
            "Debt and finance leases, net of current portion 6,736 5,757",
        ],
    )
    metrics = {m["name"]: m for m in doc["metrics"]}

    assert metrics["Long-Term Debt"]["value"] == 6_736_000_000.0


def test_wrapped_cash_flow_label_reads_value_from_next_line(tmp_path):
    doc = _extract(
        tmp_path,
        [
            "Apple Inc.",
            "FORM 10-K",
            "For the fiscal year ended September 26, 2026",
            "(In millions)",
            "CONSOLIDATED STATEMENTS OF CASH FLOWS",
            "2026 2025",
            "Cash and cash equivalents, beginning of year 30,000 29,943",
            "Net cash provided by operating activities 145,097 118,254",
            "Increase/(Decrease) in cash",
            "3,710 (794)",
        ],
    )
    metrics = {m["name"]: m for m in doc["metrics"]}

    assert metrics["Net Change in Cash"]["value"] == 3_710_000_000.0
    assert "3,710" in metrics["Net Change in Cash"]["source_snippet"]


def test_label_numbers_before_statement_columns_use_rightmost_columns(tmp_path):
    doc = _extract(
        tmp_path,
        [
            "MICROSOFT CORPORATION",
            "FORM 10-K",
            "For the fiscal year ended June 30, 2026",
            "(In millions, except per share amounts)",
            "CONSOLIDATED BALANCE SHEETS",
            "2026 2025",
            "Property and equipment, net of accumulated depreciation of 118,691 and 93,653 313,076 204,966",
            "Common stock and paid-in capital - shares authorized 24,000; outstanding 7,427 and 7,434 117,406 109,095",
        ],
    )
    metrics = {m["name"]: m for m in doc["metrics"]}

    assert metrics["Property Plant and Equipment"]["value"] == 313_076_000_000.0

def test_confidence_scores_reflect_per_metric_extraction_evidence(tmp_path):
    """Confidence must come from each metric's own extraction evidence."""
    from app.services.document_parser import _candidate_confidence

    # Identical evidence gives the same deterministic score; the simple
    # synthetic filing pattern (explicit delimiter + currency + comma +
    # primary label) remains 0.92.
    assert (
        _candidate_confidence("Total net sales: $12,500,000", "$12,500,000", 0)
        == 0.92
    )
    # Evidence factors adjust that metric's score independently.
    assert _candidate_confidence(
        "Total net sales 12,500,000",
        "12,500,000",
        0,
        on_statement_page=True,
    ) > _candidate_confidence("Total net sales 12,500,000", "12,500,000", 0)
    assert _candidate_confidence(
        "Total net sales 12,500,000",
        "12,500,000",
        0,
        on_statement_page=True,
        column_aligned=True,
    ) > _candidate_confidence(
        "Total net sales 12,500,000",
        "12,500,000",
        0,
        on_statement_page=True,
    )
    assert _candidate_confidence(
        "Accounts receivable, net 80,876", "$80,876", 0
    ) > _candidate_confidence(
        "Accounts receivable, net of allowance of $1,040 80,876", "80,876", 0
    )
    assert _candidate_confidence(
        "Net cash provided by operating activities 102,718",
        "102,718",
        0,
        on_statement_page=True,
        wrapped_continuation=True,
    ) < _candidate_confidence(
        "Net cash provided by operating activities 102,718",
        "102,718",
        0,
        on_statement_page=True,
    )
    assert _candidate_confidence(
        "Total revenue increased 8% to 383,285",
        "383,285",
        0,
        on_statement_page=True,
    ) < _candidate_confidence(
        "Total revenue 383,285",
        "383,285",
        0,
        on_statement_page=True,
    )
    assert _candidate_confidence(
        "Total revenue 383,285 unaudited", "383,285", 0, on_statement_page=True
    ) < _candidate_confidence(
        "Total revenue 383,285", "383,285", 0, on_statement_page=True
    )

    path = os.path.join(tmp_path, "multi-page.pdf")
    pdf = canvas.Canvas(path, pagesize=letter)
    y = 760
    for line in [
        "ACME INDUSTRIES INC.",
        "FORM 10-K",
        "For the fiscal year ended December 31, 2025",
        "Amounts in millions",
        "CONSOLIDATED STATEMENTS OF OPERATIONS",
        "2025 2024",
        "Total revenue $ 1,000 900",
        "Cost of revenue 400 350",
        "Income from operations 300 250",
        "Net income 200 180",
    ]:
        pdf.drawString(60, y, line)
        y -= 20
    pdf.showPage()
    y = 760
    for line in [
        "CONSOLIDATED STATEMENTS OF CASH FLOWS",
        "2025 2024",
        "Net cash provided by operating activities 150 120",
        "Depreciation, amortization, and other 50 40",
        "Increase/(Decrease) in cash",
        "10 5",
    ]:
        pdf.drawString(60, y, line)
        y -= 20
    pdf.showPage()
    pdf.save()

    doc = extract_document(path)
    scores = {m["name"]: m["confidence_score"] for m in doc["metrics"]}
    assert scores["Total Revenue"] == 0.98  # statement+col+$ token+comma+primary
    assert scores["Cost of Revenue"] == 0.91  # no $ token/comma, secondary alias
    assert scores["Net Change in Cash"] == 0.88  # wrapped continuation penalty
    assert len(set(scores.values())) >= 4
    assert all(0.50 <= score <= 0.99 for score in scores.values())

    # Re-extracting the same file is deterministic; no random jitter.
    again = extract_document(path)
    assert {
        m["name"]: m["confidence_score"] for m in again["metrics"]
    } == scores
