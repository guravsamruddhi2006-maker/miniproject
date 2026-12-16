"""
Management-ready report export for approved financial audits.

This module renders two deliverables from the *persisted* audit record:

* a professional multi-page PDF report (ReportLab), and
* an Excel-compatible CSV spreadsheet.

Design rules enforced here:

1. Read-only. Nothing in this module inserts, updates, or deletes a row. The
   approval workflow and the append-only audit trail are never touched.
2. Only approved values are exported. An audit must be ``APPROVED`` or
   ``COMPLETED``; metrics that are still ``FLAGGED`` or that were individually
   rejected in the audit trail are excluded.
3. The originally extracted value is preserved next to the approved value, so a
   reviewer correction is always visible and traceable.
4. No financial value is recalculated or invented during export. Numbers come
   straight from ``extracted_metrics``.
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    HRFlowable,
    KeepTogether,
    LongTable,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.database import UserRepository
from app.models.audit import FilingAudit, ExtractedMetricModel
from app.schemas.audit import AuditStatus, MetricStatus
from app.services.mock_data import FILING_FIXTURES

# ---------------------------------------------------------------------------
# Export policy
# ---------------------------------------------------------------------------

#: An audit may only be exported once a human (or the validation engine) has
#: approved it. Pending and rejected filings are never exported.
EXPORTABLE_AUDIT_STATUSES = frozenset(
    {AuditStatus.APPROVED.value, AuditStatus.COMPLETED.value}
)

#: Metrics that were flagged for human review and never cleared are excluded.
EXCLUDED_METRIC_STATUSES = frozenset({MetricStatus.FLAGGED.value})

#: Per-metric rejection is recorded in the audit trail (the metric row keeps its
#: previous status), so the log is the authority for that decision.
REJECTED_METRIC_LOG_ACTION = "METRIC_REJECTED"

SCOPE_FULL = "FULLY_APPROVED"
SCOPE_PARTIAL = "PARTIALLY_APPROVED"

PDF_MEDIA_TYPE = "application/pdf"
CSV_MEDIA_TYPE = "text/csv; charset=utf-8"

# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------


class ReportNotAvailableError(Exception):
    """Raised when an audit cannot be exported under the rules above."""


@dataclass
class ReportDocument:
    """A rendered export ready to be streamed to the client."""

    content: bytes
    filename: str
    media_type: str


@dataclass
class ExportMetric:
    """One approved metric, with its original and approved value."""

    name: str
    original_value: Optional[float]
    approved_value: float
    unit: str
    status: str
    corrected: bool
    confidence_score: float
    period: Optional[str]
    validation_notes: Optional[str]


@dataclass
class ReportContext:
    """Everything both renderers need, derived from the stored audit."""

    audit_id: int
    reference: str
    ticker: str
    year: int
    filing_type: str
    status: str
    scope: str
    company_name: str
    company_name_is_known: bool
    filing_name: str
    reporting_period: str
    generated_at: datetime
    generated_by: str
    approved_by: str
    approved_by_role: str
    approval_date: Optional[str]
    approval_notes: Optional[str]
    confidence_overall: float
    xbrl_accuracy: Optional[float]
    metrics: List[ExportMetric]
    excluded_metric_names: List[str] = field(default_factory=list)
    observations: List[str] = field(default_factory=list)

    @property
    def is_partial(self) -> bool:
        return self.scope == SCOPE_PARTIAL

    @property
    def scope_label(self) -> str:
        return "Partially approved" if self.is_partial else "Fully approved"

    @property
    def status_label(self) -> str:
        base = "Approved" if self.status == AuditStatus.APPROVED.value else "Completed"
        return f"{base} - partially approved" if self.is_partial else base


# ---------------------------------------------------------------------------
# Selection and context
# ---------------------------------------------------------------------------


def company_name_for(ticker: Optional[str]) -> Optional[str]:
    """Returns the curated legal company name for a ticker, when known."""
    entry = FILING_FIXTURES.get((ticker or "").upper())
    if isinstance(entry, dict):
        name = entry.get("company_name")
        if isinstance(name, str) and name.strip():
            return name.strip()
    return None


def _stored_identity(audit: FilingAudit) -> Dict[str, Any]:
    """Returns the persisted document identity, when the audit is a PDF."""
    identity = getattr(audit, "document_identity", None)
    return identity if isinstance(identity, dict) else {}


def select_exportable_metrics(
    audit: FilingAudit,
) -> Tuple[List[ExtractedMetricModel], List[ExtractedMetricModel]]:
    """
    Splits the audit metrics into (exportable, excluded).

    A metric is exportable when it was not flagged for review and was not
    individually rejected during human review. ``AUTO_VERIFIED`` metrics are
    included because they were verified by the validation engine and the audit
    that contains them is approved.
    """
    rejected_names = {
        log.metric_name
        for log in (audit.logs or [])
        if log.action == REJECTED_METRIC_LOG_ACTION and log.metric_name
    }

    included: List[ExtractedMetricModel] = []
    excluded: List[ExtractedMetricModel] = []
    for metric in audit.metrics or []:
        if metric.status in EXCLUDED_METRIC_STATUSES or metric.name in rejected_names:
            excluded.append(metric)
        else:
            included.append(metric)
    return included, excluded


def _to_export_metric(metric: ExtractedMetricModel) -> ExportMetric:
    original = metric.original_value
    if original is None:
        original = metric.value
    return ExportMetric(
        name=metric.name,
        original_value=float(original),
        approved_value=float(metric.value),
        unit=metric.unit or "USD",
        status=metric.status,
        corrected=abs(float(original) - float(metric.value)) > 1e-9,
        confidence_score=float(metric.confidence_score or 0.0),
        period=metric.period,
        validation_notes=metric.validation_notes,
    )


def _format_datetime(value: Any, fmt: str = "%d %b %Y, %H:%M UTC") -> Optional[str]:
    if value in (None, ""):
        return None
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return value
    if not isinstance(value, datetime):
        return str(value)
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).strftime(fmt)


def _person_label(user: Any) -> Tuple[str, str]:
    """Returns a (display name, role label) pair for a stored user."""
    if user is None:
        return ("Automated validation engine (no human reviewer)", "System")
    name = (getattr(user, "full_name", None) or "").strip()
    email = (getattr(user, "email", None) or "").strip()
    if name and email:
        display = f"{name} ({email})"
    else:
        display = name or email or "Unknown reviewer"
    role = (getattr(user, "role", None) or "auditor").replace("_", " ").title()
    return (display, role)


def _latest_decision_log(audit: FilingAudit):
    for log in reversed(audit.logs or []):
        if log.action and log.action.startswith("AUDIT_"):
            return log
    return None


def _reporting_period(audit: FilingAudit, metrics: Sequence[ExportMetric]) -> str:
    # The document's own period end is authoritative for a PDF; metric periods
    # are only a fallback for Direct EDGAR audits and older records.
    identity = _stored_identity(audit)
    document_period = identity.get("period_end_raw") or identity.get("period_end")
    if isinstance(document_period, str) and document_period.strip():
        return document_period.strip()

    periods: List[str] = []
    for metric in metrics:
        if metric.period and metric.period not in periods:
            periods.append(metric.period)
    if periods:
        return ", ".join(periods)
    return f"FY{audit.year}"


def build_report_context(
    audit: FilingAudit,
    requested_by: Any = None,
    now: Optional[datetime] = None,
) -> ReportContext:
    """
    Validates export eligibility and assembles the render context.

    Raises :class:`ReportNotAvailableError` when the audit is not approved or
    when no metric qualifies for export.
    """
    if audit.status not in EXPORTABLE_AUDIT_STATUSES:
        raise ReportNotAvailableError(
            f"Audit #{audit.id} is not approved yet (current status: {audit.status}). "
            "Only approved or completed audits can be exported."
        )

    included, excluded = select_exportable_metrics(audit)
    if not included:
        raise ReportNotAvailableError(
            f"Audit #{audit.id} has no approved financial values to export. "
            "Approve at least one extracted metric before generating a report."
        )

    metrics = [_to_export_metric(metric) for metric in included]
    reviewer = (
        UserRepository.get_by_id(audit.reviewer_id) if audit.reviewer_id else None
    )
    approved_by, approved_by_role = _person_label(reviewer)

    if requested_by is None:
        generated_by = "System export"
    else:
        generated_by, _ = _person_label(requested_by)

    identity = _stored_identity(audit)
    document_company = identity.get("company_name")
    if isinstance(document_company, str) and document_company.strip():
        company = document_company.strip()
    else:
        company = company_name_for(audit.ticker)
    # A PDF's own fiscal year wins over the legacy stored column, which is 0
    # when the document states no reporting year.
    year = identity.get("reporting_year") or audit.year
    decision_log = _latest_decision_log(audit)
    generated_at = now or datetime.now(timezone.utc)

    corrections = [metric.name for metric in metrics if metric.corrected]
    observations: List[str] = [
        "This report is generated from the persisted audit record. Values are "
        "not recalculated or altered during export."
    ]
    observations.append(
        f"Validation engine confidence for this filing: "
        f"{float(audit.confidence_overall or 0.0) * 100:.0f}%."
    )
    if audit.xbrl_accuracy is None:
        observations.append(
            "SEC EDGAR XBRL reconciliation was unavailable for this filing, so no "
            "ground-truth accuracy score is reported."
        )
    else:
        observations.append(
            f"SEC EDGAR XBRL ground-truth match: {float(audit.xbrl_accuracy):.1f}%."
        )
    if excluded:
        names = ", ".join(metric.name for metric in excluded)
        observations.append(
            f"{len(excluded)} metric(s) are excluded because they were flagged or "
            f"rejected during review: {names}."
        )
    if corrections:
        observations.append(
            f"{len(corrections)} value(s) were corrected by the reviewer; the "
            f"original extracted value is preserved for: {', '.join(corrections)}."
        )
    else:
        observations.append(
            "No reviewer corrections were applied; approved values match the "
            "originally extracted values."
        )

    context = ReportContext(
        audit_id=audit.id,
        reference=f"AUD-{audit.id:05d}",
        ticker=audit.ticker,
        year=int(year or 0),
        filing_type=audit.filing_type,
        status=audit.status,
        scope=SCOPE_PARTIAL if excluded else SCOPE_FULL,
        company_name=company or audit.ticker,
        company_name_is_known=company is not None,
        filing_name=audit.document_filename
        or f"{audit.ticker} {audit.filing_type} {year}",
        reporting_period=_reporting_period(audit, metrics),
        generated_at=generated_at,
        generated_by=generated_by,
        approved_by=approved_by,
        approved_by_role=approved_by_role,
        approval_date=_format_datetime(audit.reviewed_at),
        approval_notes=(decision_log.comments if decision_log else None),
        confidence_overall=float(audit.confidence_overall or 0.0),
        xbrl_accuracy=audit.xbrl_accuracy,
        metrics=metrics,
        excluded_metric_names=[metric.name for metric in excluded],
        observations=observations,
    )
    return context


def report_filename(audit: FilingAudit, extension: str, partial: bool) -> str:
    """Deterministic, filesystem-safe download name."""
    ticker = re.sub(r"[^A-Za-z0-9]+", "", (audit.ticker or "").upper()) or "AUDIT"
    suffix = "-partial" if partial else ""
    if extension == "pdf":
        return f"financial-audit-report-{audit.id}-{ticker}-{audit.year}{suffix}.pdf"
    return f"financial-audit-metrics-{audit.id}-{ticker}-{audit.year}{suffix}.csv"


# ---------------------------------------------------------------------------
# Shared formatting helpers
# ---------------------------------------------------------------------------

_CHAR_REPLACEMENTS = {
    "\u2013": "-",
    "\u2014": "-",
    "\u2212": "-",
    "\u2018": "'",
    "\u2019": "'",
    "\u201c": '"',
    "\u201d": '"',
    "\u2026": "...",
    "\u2192": "->",
    "\u2190": "<-",
    "\u2022": "-",
    "\u00a0": " ",
    "\u2032": "'",
}


def clean_text(value: Any) -> str:
    """Normalises text so it is safe for the built-in PDF fonts."""
    if value is None:
        return ""
    text = str(value)
    for source, replacement in _CHAR_REPLACEMENTS.items():
        text = text.replace(source, replacement)
    text = re.sub(r"\s+", " ", text).strip()
    # Built-in Type1 fonts are WinAnsi encoded; drop anything outside it.
    return text.encode("cp1252", "replace").decode("cp1252")


def format_amount(value: Optional[float]) -> str:
    """Currency-style amount with two decimals and thousands separators."""
    if value is None:
        return "-"
    return f"{float(value):,.2f}"


# ---------------------------------------------------------------------------
# CSV renderer
# ---------------------------------------------------------------------------

CSV_HEADERS = [
    "Audit ID",
    "Company Name",
    "Filing Name",
    "Reporting Period",
    "Metric Name",
    "Original Extracted Value",
    "Approved Value",
    "Unit / Currency",
    "Approval Status",
    "Auditor",
    "Approval Date",
    "Report Scope",
]

#: Characters that make Excel/LibreOffice treat a cell as a formula.
_CSV_DANGEROUS_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "\n")


def sanitize_csv_text(value: Any) -> str:
    """
    Neutralises spreadsheet formula injection in text cells.

    Numeric cells are written through :func:`csv_number` instead, so genuine
    negative amounts keep their leading minus sign and stay numeric.
    """
    if value is None:
        return ""
    text = str(value).replace("\r", " ").replace("\n", " ")
    if text.startswith(_CSV_DANGEROUS_PREFIXES):
        return "'" + text
    return text


def csv_number(value: Optional[float]) -> str:
    """
    Fixed two-decimal representation without a thousands separator, so Excel
    and Google Sheets read the cell as a number and keep the sign.
    """
    if value is None:
        return ""
    return f"{float(value):.2f}"


def build_csv_report(
    audit: FilingAudit,
    requested_by: Any = None,
    now: Optional[datetime] = None,
) -> ReportDocument:
    """Builds the approved-metrics CSV export."""
    context = build_report_context(audit, requested_by=requested_by, now=now)

    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, quoting=csv.QUOTE_MINIMAL, lineterminator="\r\n")
    writer.writerow(CSV_HEADERS)

    for metric in context.metrics:
        writer.writerow(
            [
                context.audit_id,
                sanitize_csv_text(context.company_name),
                sanitize_csv_text(context.filing_name),
                sanitize_csv_text(context.reporting_period),
                sanitize_csv_text(metric.name),
                csv_number(metric.original_value),
                csv_number(metric.approved_value),
                sanitize_csv_text(metric.unit),
                sanitize_csv_text(
                    "APPROVED (CORRECTED)" if metric.corrected else "APPROVED"
                ),
                sanitize_csv_text(context.approved_by),
                sanitize_csv_text(context.approval_date or ""),
                context.scope,
            ]
        )

    # UTF-8 BOM keeps Excel from mis-detecting the encoding.
    payload = ("\ufeff" + buffer.getvalue()).encode("utf-8")
    return ReportDocument(
        content=payload,
        filename=report_filename(audit, "csv", context.is_partial),
        media_type=CSV_MEDIA_TYPE,
    )


# ---------------------------------------------------------------------------
# PDF renderer
# ---------------------------------------------------------------------------

PAGE_WIDTH, PAGE_HEIGHT = A4
MARGIN = 18 * mm
CONTENT_WIDTH = PAGE_WIDTH - (2 * MARGIN)

INK = colors.HexColor("#0F172A")
MUTED = colors.HexColor("#64748B")
BRAND = colors.HexColor("#0284C7")
BRAND_DARK = colors.HexColor("#0C4A6E")
RULE = colors.HexColor("#CBD5E1")
SURFACE = colors.HexColor("#F1F5F9")
STRIPE = colors.HexColor("#F8FAFC")
CORRECTED_TINT = colors.HexColor("#FFFBEB")
SUCCESS = colors.HexColor("#047857")
SUCCESS_TINT = colors.HexColor("#ECFDF5")
WARN = colors.HexColor("#B45309")
WARN_TINT = colors.HexColor("#FFFBEB")


def _styles() -> Dict[str, ParagraphStyle]:
    base = ParagraphStyle(
        "Body",
        fontName="Helvetica",
        fontSize=9,
        leading=12.5,
        textColor=INK,
    )
    return {
        "company": ParagraphStyle(
            "Company",
            parent=base,
            fontName="Helvetica-Bold",
            fontSize=9.5,
            leading=12,
            textColor=BRAND,
            spaceAfter=2,
        ),
        "title": ParagraphStyle(
            "Title",
            parent=base,
            fontName="Helvetica-Bold",
            fontSize=22,
            leading=26,
            textColor=INK,
            spaceAfter=2,
        ),
        "subtitle": ParagraphStyle(
            "Subtitle",
            parent=base,
            fontSize=10,
            leading=13,
            textColor=MUTED,
        ),
        "section": ParagraphStyle(
            "Section",
            parent=base,
            fontName="Helvetica-Bold",
            fontSize=10.5,
            leading=13,
            textColor=BRAND_DARK,
            spaceBefore=10,
            spaceAfter=3,
        ),
        "body": ParagraphStyle("BodyText2", parent=base, fontSize=9, leading=12.5),
        "small": ParagraphStyle(
            "Small", parent=base, fontSize=8, leading=11, textColor=MUTED
        ),
        "cell": ParagraphStyle("Cell", parent=base, fontSize=8.2, leading=10.5),
        "cell_bold": ParagraphStyle(
            "CellBold",
            parent=base,
            fontName="Helvetica-Bold",
            fontSize=8.2,
            leading=10.5,
        ),
        "cell_right": ParagraphStyle(
            "CellRight",
            parent=base,
            fontName="Courier",
            fontSize=8.2,
            leading=10.5,
            alignment=TA_RIGHT,
        ),
        "cell_right_bold": ParagraphStyle(
            "CellRightBold",
            parent=base,
            fontName="Courier-Bold",
            fontSize=8.2,
            leading=10.5,
            alignment=TA_RIGHT,
        ),
        "head": ParagraphStyle(
            "Head",
            parent=base,
            fontName="Helvetica-Bold",
            fontSize=7.6,
            leading=9.6,
            textColor=colors.white,
        ),
        "head_right": ParagraphStyle(
            "HeadRight",
            parent=base,
            fontName="Helvetica-Bold",
            fontSize=7.6,
            leading=9.6,
            textColor=colors.white,
            alignment=TA_RIGHT,
        ),
        "label": ParagraphStyle(
            "Label",
            parent=base,
            fontName="Helvetica-Bold",
            fontSize=8,
            leading=10.5,
            textColor=MUTED,
        ),
        "value": ParagraphStyle("Value", parent=base, fontSize=8.6, leading=11),
        "verified": ParagraphStyle(
            "Verified",
            parent=base,
            fontName="Helvetica-Bold",
            fontSize=8,
            leading=10,
            textColor=SUCCESS,
        ),
        "corrected": ParagraphStyle(
            "Corrected",
            parent=base,
            fontName="Helvetica-Bold",
            fontSize=8,
            leading=10,
            textColor=WARN,
        ),
        "bullet": ParagraphStyle(
            "Bullet",
            parent=base,
            fontSize=8.6,
            leading=11.5,
            leftIndent=10,
            bulletIndent=2,
            spaceAfter=2,
        ),
        "note": ParagraphStyle(
            "Note", parent=base, fontSize=7.6, leading=10, textColor=MUTED
        ),
    }


def _paragraph(text: Any, style: ParagraphStyle) -> Paragraph:
    return Paragraph(escape(clean_text(text)) or "-", style)


def _section(title: str, styles: Dict[str, ParagraphStyle]) -> List[Any]:
    return [
        Paragraph(escape(title), styles["section"]),
        HRFlowable(
            width="100%",
            thickness=0.6,
            color=RULE,
            spaceBefore=0,
            spaceAfter=6,
        ),
    ]


def _status_banner(context: ReportContext, styles: Dict[str, ParagraphStyle]) -> Table:
    if context.is_partial:
        background, accent, accent_hex, text = WARN_TINT, WARN, "#B45309", "PARTIALLY APPROVED"
        detail = (
            f"{len(context.metrics)} of {len(context.metrics) + len(context.excluded_metric_names)} "
            "extracted metrics are approved and included in this report."
        )
    else:
        background, accent, accent_hex, text = SUCCESS_TINT, SUCCESS, "#047857", "APPROVED"
        detail = f"All {len(context.metrics)} extracted metrics are approved."

    badge = Paragraph(
        f'<font color="{accent_hex}"><b>{escape(text)}</b></font>',
        ParagraphStyle(
            "Badge",
            fontName="Helvetica-Bold",
            fontSize=9.5,
            leading=12,
            textColor=accent,
        ),
    )
    description = Paragraph(
        escape(detail),
        ParagraphStyle(
            "BadgeDetail",
            fontName="Helvetica",
            fontSize=8.4,
            leading=11,
            textColor=INK,
        ),
    )
    table = Table(
        [[badge, description]],
        colWidths=[CONTENT_WIDTH * 0.28, CONTENT_WIDTH * 0.72],
    )
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), background),
                ("BOX", (0, 0), (-1, -1), 0.6, accent),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    return table


def _detail_table(
    rows: Sequence[Tuple[str, Any]], styles: Dict[str, ParagraphStyle]
) -> Table:
    data = [
        [_paragraph(label, styles["label"]), _paragraph(value, styles["value"])]
        for label, value in rows
    ]
    table = Table(data, colWidths=[CONTENT_WIDTH * 0.26, CONTENT_WIDTH * 0.74])
    table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LINEBELOW", (0, 0), (-1, -2), 0.4, RULE),
                ("BACKGROUND", (0, 0), (0, -1), SURFACE),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    return table


def _amount_cell(
    value: Optional[float], width: float, styles: Dict[str, ParagraphStyle], bold: bool
) -> Paragraph:
    text = format_amount(value)
    size = 8.2
    if stringWidth(text, "Courier", size) > width - 10:
        size = 7.0
    if stringWidth(text, "Courier", size) > width - 10:
        size = 6.2
    if stringWidth(text, "Courier", size) > width - 10:
        # Extreme magnitudes: fall back to a compact billions/trillions form.
        magnitude, suffix = 1.0, ""
        for candidate, label in ((1e12, "T"), (1e9, "B"), (1e6, "M")):
            if abs(float(value)) >= candidate:
                magnitude, suffix = candidate, label
                break
        text = f"{float(value) / magnitude:,.2f}{suffix}"
    style = ParagraphStyle(
        f"Amount{bold}{size}",
        parent=styles["cell_right_bold"] if bold else styles["cell_right"],
        fontSize=size,
        leading=size + 2.2,
    )
    return Paragraph(escape(text), style)


def _metrics_table(
    context: ReportContext, styles: Dict[str, ParagraphStyle]
) -> LongTable:
    widths = [CONTENT_WIDTH * 0.34, CONTENT_WIDTH * 0.21, CONTENT_WIDTH * 0.21,
              CONTENT_WIDTH * 0.09, CONTENT_WIDTH * 0.15]
    header = [
        _paragraph("Metric", styles["head"]),
        _paragraph("Extracted Value", styles["head_right"]),
        _paragraph("Approved Value", styles["head_right"]),
        _paragraph("Unit", styles["head"]),
        _paragraph("Status", styles["head"]),
    ]
    data: List[List[Any]] = [header]
    for metric in context.metrics:
        data.append(
            [
                _paragraph(metric.name, styles["cell_bold"]),
                _amount_cell(metric.original_value, widths[1], styles, False),
                _amount_cell(metric.approved_value, widths[2], styles, True),
                _paragraph(metric.unit, styles["cell"]),
                _paragraph(
                    "Corrected" if metric.corrected else "Verified",
                    styles["corrected"] if metric.corrected else styles["verified"],
                ),
            ]
        )

    table = LongTable(data, colWidths=widths, repeatRows=1)
    commands: List[Tuple] = [
        ("BACKGROUND", (0, 0), (-1, 0), BRAND_DARK),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("GRID", (0, 0), (-1, -1), 0.4, RULE),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 4.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
    ]
    for index, metric in enumerate(context.metrics, start=1):
        if metric.corrected:
            commands.append(("BACKGROUND", (0, index), (-1, index), CORRECTED_TINT))
        elif index % 2 == 0:
            commands.append(("BACKGROUND", (0, index), (-1, index), STRIPE))
    table.setStyle(TableStyle(commands))
    return table


def _validation_result(metric: ExportMetric) -> str:
    """Human-readable validation outcome for one metric."""
    notes = clean_text(metric.validation_notes)
    if metric.corrected or notes.lower() in {"edited", "edit", "corrected", "manual edit"}:
        return "Corrected by the reviewer; the approved value was signed off."
    if notes:
        return notes
    return "No exceptions raised by the validation engine."


def _validation_table(
    context: ReportContext, styles: Dict[str, ParagraphStyle]
) -> LongTable:
    widths = [CONTENT_WIDTH * 0.30, CONTENT_WIDTH * 0.12, CONTENT_WIDTH * 0.58]
    data: List[List[Any]] = [
        [
            _paragraph("Metric", styles["head"]),
            _paragraph("Confidence", styles["head_right"]),
            _paragraph("Validation result", styles["head"]),
        ]
    ]
    for metric in context.metrics:
        data.append(
            [
                _paragraph(metric.name, styles["cell"]),
                _paragraph(f"{metric.confidence_score * 100:.0f}%", styles["cell_right"]),
                _paragraph(_validation_result(metric), styles["cell"]),
            ]
        )
    table = LongTable(data, colWidths=widths, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), BRAND_DARK),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("GRID", (0, 0), (-1, -1), 0.4, RULE),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 4.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
            ]
        )
    )
    return table


def _canvas_class(header_left: str, header_right: str, footer_left: str):
    """Canvas that stamps a corporate header/footer and 'Page X of Y'."""

    class _NumberedCanvas(canvas.Canvas):
        def __init__(self, *args, **kwargs):
            canvas.Canvas.__init__(self, *args, **kwargs)
            self._page_states: List[Dict[str, Any]] = []

        def showPage(self):  # noqa: N802 - ReportLab API
            self._page_states.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total = len(self._page_states)
            for state in self._page_states:
                self.__dict__.update(state)
                self._draw_chrome(total)
                canvas.Canvas.showPage(self)
            canvas.Canvas.save(self)

        def _draw_chrome(self, total: int) -> None:
            self.saveState()
            self.setStrokeColor(RULE)
            self.setLineWidth(0.6)
            self.line(MARGIN, PAGE_HEIGHT - 13.5 * mm, PAGE_WIDTH - MARGIN, PAGE_HEIGHT - 13.5 * mm)
            self.setFont("Helvetica-Bold", 7.4)
            self.setFillColor(BRAND_DARK)
            self.drawString(MARGIN, PAGE_HEIGHT - 12 * mm, header_left)
            self.setFont("Helvetica", 7.4)
            self.setFillColor(MUTED)
            self.drawRightString(PAGE_WIDTH - MARGIN, PAGE_HEIGHT - 12 * mm, header_right)

            self.line(MARGIN, 13 * mm, PAGE_WIDTH - MARGIN, 13 * mm)
            self.setFont("Helvetica", 7.2)
            self.setFillColor(MUTED)
            self.drawString(MARGIN, 9.6 * mm, footer_left)
            self.drawRightString(
                PAGE_WIDTH - MARGIN,
                9.6 * mm,
                f"Page {self._pageNumber} of {total}",
            )
            self.restoreState()

    return _NumberedCanvas


def build_pdf_report(
    audit: FilingAudit,
    requested_by: Any = None,
    now: Optional[datetime] = None,
) -> ReportDocument:
    """Builds the professional PDF report."""
    context = build_report_context(audit, requested_by=requested_by, now=now)
    styles = _styles()

    story: List[Any] = []
    story.append(
        _paragraph(
            context.company_name.upper() if context.company_name_is_known else context.company_name,
            styles["company"],
        )
    )
    story.append(Paragraph("Financial Audit Report", styles["title"]))
    story.append(
        Paragraph(
            escape(
                f"{context.ticker} | Form {context.filing_type} | Fiscal Year {context.year}"
            ),
            styles["subtitle"],
        )
    )
    story.append(Spacer(1, 8))
    story.append(_status_banner(context, styles))
    story.append(Spacer(1, 4))

    # 1. Report details -----------------------------------------------------
    story.extend(_section("1. Report Details", styles))
    detail_rows: List[Tuple[str, Any]] = [
        ("Report title", "Financial Audit Report"),
        ("Reference ID", f"{context.reference} (Audit #{context.audit_id})"),
        ("Company", context.company_name),
        ("Filing / document", context.filing_name),
        ("Reporting period", context.reporting_period),
        ("Report generated", _format_datetime(context.generated_at)),
        ("Generated by", context.generated_by),
        ("Approval status", context.status_label),
    ]
    story.append(_detail_table(detail_rows, styles))

    # 2. Metrics ------------------------------------------------------------
    story.append(Spacer(1, 6))
    story.extend(_section("2. Approved Financial Metrics", styles))
    story.append(_metrics_table(context, styles))
    story.append(Spacer(1, 4))
    story.append(
        Paragraph(
            escape(
                "Amounts are shown in the unit listed for each metric, using the "
                "values stored in the audit record. 'Extracted Value' is "
                "the figure first captured from the filing; 'Approved Value' is the "
                "figure signed off by the auditor. Rows highlighted in amber were "
                "corrected during review."
            ),
            styles["note"],
        )
    )

    # 3. Observations -------------------------------------------------------
    story.append(Spacer(1, 6))
    observation_block: List[Any] = list(
        _section("3. Audit Observations and Validation Results", styles)
    )
    for observation in context.observations:
        observation_block.append(
            Paragraph(escape(clean_text(observation)), styles["bullet"], bulletText="-")
        )
    # Keep the short summary together so a bullet is never split across pages.
    story.append(KeepTogether(observation_block))
    story.append(Spacer(1, 6))
    story.append(_validation_table(context, styles))

    # 4. Approval -----------------------------------------------------------
    approval_block: List[Any] = list(_section("4. Approval and Certification", styles))
    approval_block.append(
        _detail_table(
            [
                ("Approved by", context.approved_by),
                ("Reviewer role", context.approved_by_role),
                ("Approval date", context.approval_date or "Not recorded"),
                (
                    "Reviewer comments",
                    context.approval_notes or "No sign-off comment was recorded.",
                ),
                (
                    "Audit reference",
                    f"{context.reference} | {context.ticker} {context.filing_type} "
                    f"FY{context.year} | status {context.status}",
                ),
                ("Report scope", context.scope_label),
            ],
            styles,
        )
    )
    story.append(KeepTogether(approval_block))

    story.append(Spacer(1, 10))
    story.append(
        Paragraph(
            escape(
                "This report was produced by the Financial Filing Auditor "
                "human-in-the-loop system and contains only values approved during "
                "audit review. It is intended for internal management, finance, and "
                "executive review. The complete decision history, including every "
                "correction and rejection, remains available in the append-only "
                "audit trail."
            ),
            styles["note"],
        )
    )

    buffer = io.BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=MARGIN,
        rightMargin=MARGIN,
        topMargin=20 * mm,
        bottomMargin=18 * mm,
        title=f"Financial Audit Report - {context.reference}",
        author="Financial Filing Auditor",
        subject=(
            f"{context.company_name} {context.filing_type} FY{context.year} "
            "approved financial metrics"
        ),
        creator="Financial Filing Auditor",
    )
    canvas_factory = _canvas_class(
        header_left="Financial Filing Auditor  |  Financial Audit Report",
        header_right=(
            f"{context.ticker}  |  FY{context.year}  |  {context.reference}"
            + ("  |  PARTIAL" if context.is_partial else "")
        ),
        footer_left=(
            "Confidential - prepared for management review. Generated "
            f"{_format_datetime(context.generated_at)}."
        ),
    )
    document.build(story, canvasmaker=canvas_factory)

    return ReportDocument(
        content=buffer.getvalue(),
        filename=report_filename(audit, "pdf", context.is_partial),
        media_type=PDF_MEDIA_TYPE,
    )
