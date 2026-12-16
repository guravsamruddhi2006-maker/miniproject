"""
Audit Service: Autonomous Financial Extraction, Rule-Based Validation, and Ground-Truth XBRL Engine.
Applies accounting identities, confidence scoring thresholds, YoY anomaly detection,
and cross-references SEC EDGAR XBRL facts.
"""
import os
import uuid
from typing import List, Tuple, Dict, Any, Optional
from app.database import AuditRepository, DocumentRepository
from app.core.config import UPLOAD_DIR
from app.models.audit import FilingAudit
from app.schemas.audit import AuditStatus, MetricStatus
from app.services.mock_data import FILING_FIXTURES
from app.services.document_parser import (
    validate_pdf_file,
    sanitize_filename,
    extract_document,
)
from app.services.document_identity import build_reference, storage_ticker
from app.services.xbrl_service import reconcile_metrics_with_xbrl

CONFIDENCE_THRESHOLD = 0.85

# The upload directory is resolved once by app.core.config (absolute,
# independent of the process working directory).
os.makedirs(UPLOAD_DIR, exist_ok=True)


def _resolve_equity(
    metric_map: Dict[str, Dict[str, Any]],
    liabilities_metric: Dict[str, Any],
    metrics: List[Dict[str, Any]],
) -> Optional[float]:
    """
    Resolves the company's equity for the balance-sheet identity check.

    Preference order:
    1. A dedicated ``Shareholders' Equity`` metric.
    2. An ``equity`` hint attached to the Total Liabilities metric.
    3. An ``equity`` hint attached to any other metric for the same filing.

    Returns ``None`` when the filing carries no equity data. Callers must not
    fall back to a global constant, because that would apply one company's
    balance sheet to another company's filing.
    """
    equity_metric = metric_map.get("Shareholders' Equity")
    if equity_metric is not None and equity_metric.get("value") is not None:
        return float(equity_metric["value"])

    if liabilities_metric.get("equity") is not None:
        return float(liabilities_metric["equity"])

    for candidate in metrics:
        if candidate.get("equity") is not None:
            return float(candidate["equity"])

    return None


def run_validation_checks(metrics: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], bool, float]:
    """
    Validates extracted metrics against:
    1. Confidence Score Threshold (< 0.85 flags item)
    2. Year-over-Year variance anomalies (> 30% flags item)
    3. Accounting balance identity: Assets == Liabilities + Equity
    """
    requires_human_review = False
    total_confidence = 0.0
    metric_map = {m["name"]: m for m in metrics}

    validated_metrics = []

    for m in metrics:
        metric_copy = dict(m)
        score = metric_copy.get("confidence_score", 1.0)
        total_confidence += score
        status = MetricStatus.AUTO_VERIFIED.value
        notes = []

        # 1. Confidence Threshold Rule
        if score < CONFIDENCE_THRESHOLD:
            status = MetricStatus.FLAGGED.value
            notes.append(f"Confidence score ({(score * 100):.0f}%) is below the {int(CONFIDENCE_THRESHOLD * 100)}% threshold.")
            requires_human_review = True

        # 2. Year-over-Year Anomaly Rule
        prior = metric_copy.get("prior_year_value")
        if prior is not None:
            curr = metric_copy["value"]
            if prior == 0:
                notes.append("YoY variance could not be computed because the prior-year value is zero.")
            else:
                pct_change = abs((curr - prior) / prior) * 100
                if pct_change > 30:
                    notes.append(f"YoY variance of {pct_change:.1f}% exceeds 30% volatility threshold.")
                    status = MetricStatus.FLAGGED.value
                    requires_human_review = True

        # 3. Accounting Balance Sheet Rule (Assets == Liabilities + Equity)
        if metric_copy.get("name") == "Total Liabilities":
            assets_metric = metric_map.get("Total Assets")
            equity = _resolve_equity(metric_map, metric_copy, metrics)

            if assets_metric is not None and equity is not None:
                total_assets = assets_metric.get("value")
                if total_assets:
                    calc_assets = metric_copy["value"] + equity
                    diff_pct = abs(total_assets - calc_assets) / total_assets
                    if diff_pct > 0.05:
                        status = MetricStatus.FLAGGED.value
                        notes.append("Balance Sheet Imbalance: Assets != Liabilities + Equity (variance > 5%).")
                        requires_human_review = True
            elif assets_metric is not None:
                # Never substitute another company's equity figure. Surface the
                # missing data instead of inventing a value.
                notes.append("Balance Sheet identity not verified: equity data is unavailable.")

        metric_copy["status"] = status
        metric_copy["validation_notes"] = " ".join(notes) if notes else None
        validated_metrics.append(metric_copy)

    avg_confidence = round(total_confidence / len(metrics), 2) if metrics else 1.0
    return validated_metrics, requires_human_review, avg_confidence


def execute_audit(
    user_id: int,
    ticker: str,
    year: int,
    filing_type: str = "10-K",
    custom_metrics: Optional[List[Dict[str, Any]]] = None,
    document_id: Optional[int] = None,
    reference: Optional[Dict[str, Any]] = None,
    document_identity: Optional[Dict[str, Any]] = None,
) -> FilingAudit:
    """
    Executes financial filing extraction, runs the validation engine, compares
    with XBRL ground truth, and persists the filing to SQLite.

    ``reference`` is supplied only by the PDF intake workflow. It carries the
    document-derived identity and whether SEC reconciliation is allowed. When it
    is ``None`` the Direct EDGAR workflow uses the explicit ticker/year exactly
    as before.

    Approval policy (identical for the ticker and PDF-intake pathways):

    * No intake pathway auto-approves a filing. Every new audit is stored as
      ``PENDING_REVIEW`` with ``requires_human_review = True``.
    * Validation flags (low confidence, a year-over-year move above 30%, or a
      balance-sheet imbalance above 5%) remain visible on the affected metrics,
      but they never bypass or replace the mandatory human decision.
    """
    ticker_clean = ticker.upper().strip()
    year_str = str(year)

    if custom_metrics is not None:
        raw_metrics = [dict(metric) for metric in custom_metrics]
    elif ticker_clean in FILING_FIXTURES and year_str in FILING_FIXTURES[ticker_clean]:
        raw_metrics = [dict(metric) for metric in FILING_FIXTURES[ticker_clean][year_str]]
    else:
        raise ValueError(
            f"No curated filing data is available for {ticker_clean} {year}. "
            "Upload the filing PDF or choose a supported ticker."
        )

    if not raw_metrics:
        raise ValueError(
            "No supported financial metrics could be extracted from this filing."
        )

    # Attach the reporting period when the source did not provide one. PDF
    # metrics keep whatever period the document actually stated; the form year
    # must never be written into a document-derived period.
    if custom_metrics is None:
        for metric in raw_metrics:
            if not metric.get("period"):
                metric["period"] = f"FY{year}"

    # 1. Run validation engine
    validated_metrics, requires_review, confidence_overall = run_validation_checks(raw_metrics)

    # 2. Reconcile against SEC EDGAR XBRL ground-truth facts. When SEC data is
    # unavailable the service returns ``None`` rather than inventing a score.
    if reference is not None:
        reference_ticker = reference.get("ticker") or ticker_clean
        reference_year = reference.get("year") or year
        xbrl_report = reconcile_metrics_with_xbrl(
            validated_metrics,
            reference_ticker,
            reference_year,
            reference=reference,
        )
    else:
        xbrl_report = reconcile_metrics_with_xbrl(
            validated_metrics, ticker_clean, year
        )
    xbrl_acc = xbrl_report.get("overall_accuracy_percentage")

    status = AuditStatus.PENDING_REVIEW.value
    requires_human_review = True
    # 3. Persist to SQLite
    audit = AuditRepository.create_audit(
        user_id=user_id,
        ticker=ticker_clean,
        year=year,
        filing_type=filing_type,
        status=status,
        requires_human_review=requires_human_review,
        confidence_overall=confidence_overall,
        metrics=validated_metrics,
        document_id=document_id,
        xbrl_accuracy=xbrl_acc,
        document_identity=document_identity,
        validation_flagged=requires_review,
    )

    return audit


def process_pdf_document_audit(
    user_id: int,
    file_bytes: bytes,
    filename: str,
    filing_type: str = "10-K",
) -> FilingAudit:
    """
    Validates an uploaded PDF, parses its text and tables, extracts only the
    metrics that are actually present, derives the document's own company and
    reporting identity, and returns the fully registered audit.

    Company, reporting year, and currency come from the document. The upload
    form does not supply a ticker or year, and no default is applied. SEC
    reconciliation runs only when ``build_reference`` verifies the identity.
    """
    # 1. Validate PDF file (size, magic bytes, empty uploads)
    valid, err_msg = validate_pdf_file(file_bytes, filename)
    if not valid:
        raise ValueError(err_msg)

    # 2. Store the file securely under a neutral document name. The filename is
    # sanitized because it comes from the client and must never escape the
    # upload directory.
    sanitized_name = sanitize_filename(filename)
    stored_name = f"PDF_{uuid.uuid4().hex[:8]}_{sanitized_name}"
    saved_path = os.path.join(UPLOAD_DIR, stored_name)

    with open(saved_path, "wb") as handle:
        handle.write(file_bytes)

    doc = None
    try:
        # 3. Extract text, page count, preview, real metrics, and identity.
        # Corrupt, encrypted, scanned, or text-less PDFs raise a clear
        # ValueError. No fiscal_year is passed: the document is the only source
        # of its reporting period.
        document_data = extract_document(saved_path)
        extracted_metrics = document_data["metrics"]
        identity = document_data.get("identity") or {}

        if not extracted_metrics:
            raise ValueError(
                "No supported financial metrics could be extracted from this "
                "PDF. The document may use an unsupported layout or contain no "
                "recognisable financial statement lines."
            )

        # 4. Decide whether the document identifies a verified SEC reference.
        reference = build_reference(identity, extracted_metrics)
        stored_ticker = storage_ticker(identity, reference)
        stored_year = int(reference.get("year") or 0)

        # 5. Create the document record only after parsing succeeds, so a bad
        # upload does not leave an orphaned database row.
        doc = DocumentRepository.create_document(
            filename=sanitized_name,
            file_path=saved_path,
            file_size=len(file_bytes),
            mime_type="application/pdf",
            page_count=document_data["page_count"],
            text_preview=document_data["text_preview"],
            identity=identity,
        )

        # 6. Execute the audit with the extracted document metrics. The stored
        # ticker/year describe the document itself; reconciliation only uses
        # the verified reference carried in ``reference``.
        audit = execute_audit(
            user_id=user_id,
            ticker=stored_ticker,
            year=stored_year,
            filing_type=filing_type,
            custom_metrics=extracted_metrics,
            document_id=doc.id,
            reference=reference,
            document_identity=identity,
        )
    except Exception:
        # Do not keep untrusted/partial files or document rows around when
        # processing fails before an audit is committed.
        if doc is not None:
            try:
                DocumentRepository.delete_document(doc.id)
            except Exception:
                pass
        try:
            os.remove(saved_path)
        except OSError:
            pass
        raise

    return audit
