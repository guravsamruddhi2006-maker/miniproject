"""
Export endpoints for approved audit reports.

Both routes reuse the existing ownership/role guards from ``app.api.audit`` so
an export is exactly as restricted as reading the audit itself:

* the owner of the filing may export it;
* senior auditors and administrators may export any filing;
* every other authenticated user receives 403;
* unauthenticated requests receive 401.

The endpoints are read-only: they never write to the database, never change a
metric, and never append to the audit trail.
"""
from fastapi import APIRouter, Depends, HTTPException, Response, status

from app.api.audit import _get_audit_or_404, _require_audit_access
from app.api.deps import get_current_user
from app.models.user import User
from app.services.report_service import (
    ReportNotAvailableError,
    build_csv_report,
    build_pdf_report,
)

router = APIRouter(prefix="/audit", tags=["Audit Export"])


def _content_disposition(filename: str) -> str:
    return f'attachment; filename="{filename}"'


def _render(renderer, audit_id: int, current_user: User) -> Response:
    audit = _get_audit_or_404(audit_id)
    _require_audit_access(audit, current_user)

    try:
        document = renderer(audit, requested_by=current_user)
    except ReportNotAvailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    return Response(
        content=document.content,
        media_type=document.media_type,
        headers={
            "Content-Disposition": _content_disposition(document.filename),
            "Cache-Control": "no-store",
        },
    )


@router.get("/{audit_id}/export/pdf")
def export_audit_pdf(audit_id: int, current_user: User = Depends(get_current_user)):
    """
    Downloads the approved metrics of a filing as a management-ready PDF report.

    Returns 409 when the audit is not approved yet or when no metric has been
    approved.
    """
    return _render(build_pdf_report, audit_id, current_user)


@router.get("/{audit_id}/export/csv")
def export_audit_csv(audit_id: int, current_user: User = Depends(get_current_user)):
    """
    Downloads the approved metrics of a filing as an Excel-compatible CSV file.

    Returns 409 when the audit is not approved yet or when no metric has been
    approved.
    """
    return _render(build_csv_report, audit_id, current_user)
