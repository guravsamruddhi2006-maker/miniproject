"""
Financial Filing Audit endpoints connected to SQLite persistence, PDF document intake,
immutable audit logs, and SEC XBRL ground-truth verification.
"""
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from app.api.deps import get_current_user, has_min_role
from app.database import AuditRepository, AuditLogRepository
from app.models.audit import FilingAudit
from app.models.user import User
from app.schemas.audit import (
    AuditCreate,
    AuditResponse,
    AuditStatus,
    AuditLogResponse,
    HumanReviewPayload,
    XBRLReconciliationResponse,
)
from app.services.audit_service import execute_audit, process_pdf_document_audit
from app.services.document_identity import audit_document_identity
from app.services.xbrl_service import reconcile_metrics_with_xbrl

router = APIRouter(prefix="/audit", tags=["Filing Audit"])

# Role required to read or review another user's filing.
PRIVILEGED_REVIEW_ROLE = "senior_auditor"


def _is_privileged_reviewer(user: User) -> bool:
    """Senior auditors and administrators may work across owners."""
    return has_min_role(user, PRIVILEGED_REVIEW_ROLE)


def _get_audit_or_404(audit_id: int) -> FilingAudit:
    audit = AuditRepository.get_audit(audit_id)
    if not audit:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Audit with ID {audit_id} not found.",
        )
    return audit


def _require_audit_access(audit: FilingAudit, user: User) -> None:
    """
    Enforces per-filing ownership.

    The owner always has access. Senior auditors and administrators have
    cross-owner access for review. Every other authenticated user is denied.
    """
    if audit.user_id != user.id and not _is_privileged_reviewer(user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to access this audit.",
        )


def _audit_response(audit: FilingAudit) -> AuditResponse:
    """Serialises an audit plus its document-derived identity (PDF only)."""
    data = audit.to_dict()
    data["document_identity"] = audit_document_identity(audit)
    # Direct EDGAR audits use curated filing fixtures; PDF audits use the
    # rule-based document parser. Neither value is a financial accuracy score.
    data["confidence_method"] = (
        "rule_based_document_extraction_v1"
        if getattr(audit, "document_id", None) is not None
        else "curated_filing_fixture"
    )
    return AuditResponse(**data)


@router.post("/create", response_model=AuditResponse, status_code=status.HTTP_201_CREATED)
def create_audit(
    audit_in: AuditCreate, current_user: User = Depends(get_current_user)
):
    """
    Initiates an audit for a ticker and year, executes validation engine, and saves to SQLite.
    """
    audit = execute_audit(
        user_id=current_user.id,
        ticker=audit_in.ticker,
        year=audit_in.year,
        filing_type=audit_in.filing_type,
    )
    return _audit_response(audit)


@router.post("/upload-pdf", response_model=AuditResponse, status_code=status.HTTP_201_CREATED)
async def upload_pdf_audit(
    file: UploadFile = File(...),
    filing_type: str = Form("10-K"),
    ticker: Optional[str] = Form(None),
    year: Optional[int] = Form(None),
    current_user: User = Depends(get_current_user),
):
    """
    Uploads a corporate PDF filing (Form 10-K/10-Q), extracts financial metrics
    and the document's own company/reporting identity, validates values, and
    initiates the audit.

    The PDF workflow is independent of Direct EDGAR intake. ``ticker`` and
    ``year`` are accepted only for backwards compatibility with older clients;
    they are deliberately ignored. The document is the source of truth, and SEC
    reconciliation runs only when the document identifies a verified reference
    company and reporting period.
    """
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported document format: Only PDF files (.pdf) are currently supported.",
        )

    file_bytes = await file.read()
    try:
        # PDF parsing, SQLite writes, and SEC reconciliation are synchronous
        # and can take tens of seconds. Running them in the threadpool keeps
        # the event loop accepting and answering requests; blocking it on
        # Windows can also abort pending Proactor accepts (WinError 64).
        audit = await run_in_threadpool(
            process_pdf_document_audit,
            user_id=current_user.id,
            file_bytes=file_bytes,
            filename=file.filename,
            filing_type=filing_type,
        )
        return _audit_response(audit)
    except ValueError as val_err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(val_err),
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error processing PDF document: {str(e)}",
        )


@router.get("/sample", response_model=AuditResponse)
def get_sample_audit(current_user: User = Depends(get_current_user)):
    """
    Returns an active sample audit for AAPL 2023.
    """
    history = AuditRepository.list_history(limit=1, user_id=current_user.id)
    if history:
        return _audit_response(history[0])

    sample = execute_audit(
        user_id=current_user.id,
        ticker="AAPL",
        year=2023,
        filing_type="10-K",
    )
    return _audit_response(sample)


@router.get("/history", response_model=List[AuditResponse])
def get_audit_history(current_user: User = Depends(get_current_user)):
    """
    Lists past filings audited and their human review status.

    Regular auditors only see their own filings. Senior auditors and
    administrators see the whole review queue. Declared before the dynamic
    ``/{audit_id}`` route so that "history" is not parsed as an integer audit
    identifier.
    """
    user_filter = None if _is_privileged_reviewer(current_user) else current_user.id
    audits = AuditRepository.list_history(limit=50, user_id=user_filter)
    return [_audit_response(a) for a in audits]


@router.get("/{audit_id}", response_model=AuditResponse)
def get_audit(audit_id: int, current_user: User = Depends(get_current_user)):
    """
    Retrieves an audit and its extracted metrics by ID.
    """
    audit = _get_audit_or_404(audit_id)
    _require_audit_access(audit, current_user)
    return _audit_response(audit)


@router.get("/{audit_id}/logs", response_model=List[AuditLogResponse])
def get_audit_logs(audit_id: int, current_user: User = Depends(get_current_user)):
    """
    Returns the immutable append-only audit trail logs for this filing.
    """
    audit = _get_audit_or_404(audit_id)
    _require_audit_access(audit, current_user)
    logs = AuditLogRepository.get_logs_for_audit(audit_id)
    return [AuditLogResponse(**l.to_dict()) for l in logs]


@router.get("/{audit_id}/xbrl-reconciliation", response_model=XBRLReconciliationResponse)
def get_xbrl_reconciliation(audit_id: int, current_user: User = Depends(get_current_user)):
    """
    Returns ground-truth reconciliation comparing extracted metrics against official SEC XBRL facts.

    PDF audits are re-classified from the stored document text. If the document
    does not identify a verified reference company and reporting period, the
    endpoint returns ``comparison_status = "NOT_COMPARABLE"`` with no accuracy
    score. Direct EDGAR audits continue to use the user-selected ticker/year.
    """
    audit = _get_audit_or_404(audit_id)
    _require_audit_access(audit, current_user)
    metrics_dicts = [m.to_dict() for m in audit.metrics]

    identity = audit_document_identity(audit)
    if identity is not None:
        reference = {
            "comparison_allowed": identity.get("comparison_allowed", False),
            "reason": identity.get("unavailable_reason"),
            "ticker": identity.get("reference_ticker"),
            "year": identity.get("reference_year"),
            "source": identity.get("reference_source"),
            "cik": identity.get("reference_cik"),
            "verified_company_name": identity.get("reference_company"),
            "company_name": identity.get("company_name"),
            "period_end": identity.get("period_end"),
            "period_type": identity.get("period_type"),
            "period_months": identity.get("period_months"),
            "currency": identity.get("currency"),
        }
        report = reconcile_metrics_with_xbrl(
            metrics_dicts,
            reference.get("ticker") or audit.ticker,
            reference.get("year") or audit.year,
            reference=reference,
        )
    else:
        report = reconcile_metrics_with_xbrl(metrics_dicts, audit.ticker, audit.year)

    return XBRLReconciliationResponse(**report)


@router.post("/{audit_id}/review", response_model=AuditResponse)
def submit_human_review(
    audit_id: int,
    payload: HumanReviewPayload,
    current_user: User = Depends(get_current_user),
):
    """
    Submits an authorised human auditor decision.

    ``SAVE`` persists corrections and leaves the filing in ``PENDING_REVIEW``.
    ``APPROVE`` and ``REJECT`` are final decisions: approval is never automatic
    and rejection always requires a written reason. Owners may review their own
    filings; reviewing another user's filing is reserved for senior auditors and
    administrators.

    Every change is written in one transaction and appended to the immutable
    audit trail, including the previous value, the new value, and — when a
    genuine SEC fact exists — the SEC value and the variance before and after
    the correction.
    """
    existing = _get_audit_or_404(audit_id)

    if existing.user_id != current_user.id and not _is_privileged_reviewer(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "Only a senior auditor or administrator can review another "
                "user's audit."
            ),
        )

    decision = payload.overall_decision.value
    reason = (payload.comments or "").strip()

    if decision == "REJECT" and not reason:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A rejection reason is required.",
        )

    updates = [item.model_dump() for item in payload.metric_updates]
    known_metrics = {metric.name for metric in existing.metrics}
    for update in updates:
        name = update.get("metric_name")
        if name not in known_metrics:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unknown metric: {name!r}.",
            )
        if update.get("corrected_value") is not None and not (
            update.get("reviewer_notes") or ""
        ).strip():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"A reason is required when correcting {name}.",
            )

    # Build the SEC context for the modification history from the same genuine
    # reconciliation the review page displays. Failure to reach SEC must never
    # block a human decision; the trail then records that no SEC fact was
    # comparable.
    sec_context = _build_review_sec_context(existing)

    try:
        updated_audit = AuditRepository.update_review(
            audit_id=audit_id,
            reviewer_id=current_user.id,
            overall_decision=decision,
            metric_updates=updates,
            comments=payload.comments,
            sec_context=sec_context,
        )
    except ValueError as exc:
        message = str(exc)
        status_code = (
            status.HTTP_409_CONFLICT
            if "already" in message.lower()
            else status.HTTP_400_BAD_REQUEST
        )
        raise HTTPException(status_code=status_code, detail=message)

    return _audit_response(updated_audit)


def _build_review_sec_context(audit: FilingAudit) -> dict:
    """
    Returns ``{metric_name: {"xbrl_value": number}}`` from a genuine SEC
    reconciliation, or an empty mapping when no comparison is available.
    """
    try:
        identity = audit_document_identity(audit)
        metrics_dicts = [m.to_dict() for m in audit.metrics]
        if identity is not None:
            reference = {
                "comparison_allowed": identity.get("comparison_allowed", False),
                "reason": identity.get("unavailable_reason"),
                "ticker": identity.get("reference_ticker"),
                "year": identity.get("reference_year"),
                "source": identity.get("reference_source"),
                "cik": identity.get("reference_cik"),
                "verified_company_name": identity.get("reference_company"),
                "company_name": identity.get("company_name"),
                "period_end": identity.get("period_end"),
                "period_type": identity.get("period_type"),
                "period_months": identity.get("period_months"),
                "currency": identity.get("currency"),
            }
            report = reconcile_metrics_with_xbrl(
                metrics_dicts,
                reference.get("ticker") or audit.ticker,
                reference.get("year") or audit.year,
                reference=reference,
            )
        else:
            report = reconcile_metrics_with_xbrl(
                metrics_dicts, audit.ticker, audit.year
            )
    except Exception:
        return {}

    context = {}
    for item in report.get("items") or []:
        if not item.get("comparable"):
            continue
        xbrl_value = item.get("xbrl_value")
        metric_name = item.get("metric_name")
        if metric_name and xbrl_value is not None:
            context[metric_name] = {"xbrl_value": xbrl_value}
    return context
