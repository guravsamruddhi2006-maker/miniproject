"""
Audit Service: Autonomous Financial Extraction, Rule-Based Validation, and Ground-Truth XBRL Engine.
Applies accounting identities, confidence scoring thresholds, YoY anomaly detection,
and cross-references SEC EDGAR XBRL facts.
"""
import os
import shutil
from typing import List, Tuple, Dict, Any, Optional
from app.database import AuditRepository, DocumentRepository
from app.models.audit import FilingAudit
from app.schemas.audit import AuditStatus, MetricStatus
from app.services.mock_data import FILING_FIXTURES
from app.services.document_parser import (
    validate_pdf_file,
    extract_metrics_from_document,
)
from app.services.xbrl_service import reconcile_metrics_with_xbrl

CONFIDENCE_THRESHOLD = 0.85
UPLOAD_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "uploads")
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
) -> FilingAudit:
    """
    Executes financial filing extraction, runs validation engine, compares with XBRL ground truth, and persists to SQLite.
    """
    ticker_clean = ticker.upper().strip()
    year_str = str(year)

    if custom_metrics:
        raw_metrics = custom_metrics
    elif ticker_clean in FILING_FIXTURES and year_str in FILING_FIXTURES[ticker_clean]:
        raw_metrics = FILING_FIXTURES[ticker_clean][year_str]
    else:
        # Fallback realistic dataset
        raw_metrics = [
            {"name": "Total Revenue", "value": 50000000000.0, "unit": "USD", "confidence_score": 0.94, "source_snippet": f"Consolidated revenues for {ticker_clean} in {year}."},
            {"name": "Net Income", "value": 8500000000.0, "unit": "USD", "confidence_score": 0.70, "source_snippet": f"Net income reported for {year}."},
            {"name": "Operating Cash Flow", "value": 12000000000.0, "unit": "USD", "confidence_score": 0.92, "source_snippet": "Cash generated by operations."},
            {"name": "Total Assets", "value": 80000000000.0, "unit": "USD", "confidence_score": 0.96, "source_snippet": "Consolidated assets."},
            {"name": "Total Liabilities", "value": 45000000000.0, "unit": "USD", "confidence_score": 0.75, "source_snippet": "Consolidated liabilities."},
            {"name": "Gross Profit", "value": 22000000000.0, "unit": "USD", "confidence_score": 0.93, "source_snippet": "Gross profit for the period."},
            {"name": "Operating Income", "value": 11000000000.0, "unit": "USD", "confidence_score": 0.91, "source_snippet": "Operating income from operations."},
            {"name": "Diluted EPS", "value": 3.45, "unit": "USD", "confidence_score": 0.98, "source_snippet": "Diluted earnings per common share."},
        ]

    # 1. Run validation engine
    validated_metrics, requires_review, confidence_overall = run_validation_checks(raw_metrics)

    # 2. Reconcile against SEC EDGAR XBRL ground-truth facts
    xbrl_report = reconcile_metrics_with_xbrl(validated_metrics, ticker_clean, year)
    xbrl_acc = xbrl_report["overall_accuracy_percentage"]

    status = AuditStatus.PENDING_REVIEW.value if requires_review else AuditStatus.APPROVED.value

    # 3. Persist to SQLite
    audit = AuditRepository.create_audit(
        user_id=user_id,
        ticker=ticker_clean,
        year=year,
        filing_type=filing_type,
        status=status,
        requires_human_review=requires_review,
        confidence_overall=confidence_overall,
        metrics=validated_metrics,
        document_id=document_id,
        xbrl_accuracy=xbrl_acc,
    )

    return audit


def process_pdf_document_audit(
    user_id: int,
    file_bytes: bytes,
    filename: str,
    ticker: str,
    year: int,
    filing_type: str = "10-K",
) -> FilingAudit:
    """
    Validates uploaded PDF, parses document tables & text, runs validations & XBRL reconciliation,
    and returns the fully registered audit.
    """
    # 1. Validate PDF file
    valid, err_msg = validate_pdf_file(file_bytes, filename)
    if not valid:
        raise ValueError(err_msg)

    # 2. Store file securely on disk
    safe_filename = f"{ticker.upper()}_{year}_{filename.replace(' ', '_')}"
    saved_path = os.path.join(UPLOAD_DIR, safe_filename)
    with open(saved_path, "wb") as f:
        f.write(file_bytes)

    # 3. Create document record in database
    doc = DocumentRepository.create_document(
        filename=filename,
        file_path=saved_path,
        file_size=len(file_bytes),
        mime_type="application/pdf",
    )

    # 4. Extract metrics from PDF using parser
    extracted_metrics = extract_metrics_from_document(saved_path)

    # 5. Execute audit with extracted document metrics
    audit = execute_audit(
        user_id=user_id,
        ticker=ticker,
        year=year,
        filing_type=filing_type,
        custom_metrics=extracted_metrics,
        document_id=doc.id,
    )

    return audit
