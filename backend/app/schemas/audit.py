"""
Audit schemas defining request and response contracts for financial filing extractions and reviews.
Includes append-only audit trail logs and SEC XBRL ground-truth reconciliation models.
"""
from datetime import datetime
from enum import Enum
from typing import List, Optional
from pydantic import BaseModel, Field, ConfigDict


class AuditStatus(str, Enum):
    PENDING_REVIEW = "PENDING_REVIEW"
    FLAGGED = "FLAGGED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    COMPLETED = "COMPLETED"


class MetricStatus(str, Enum):
    AUTO_VERIFIED = "AUTO_VERIFIED"
    FLAGGED = "FLAGGED"
    MANUALLY_EDITED = "MANUALLY_EDITED"
    APPROVED = "APPROVED"


class ExtractedMetric(BaseModel):
    id: Optional[int] = None
    name: str = Field(..., description="e.g. Total Revenue, Net Income, Total Assets")
    value: float = Field(..., description="Numerical value parsed from the filing")
    original_value: Optional[float] = Field(
        default=None,
        description="Value first extracted from the filing, preserved after human correction",
    )
    unit: str = Field(default="USD", description="Currency or unit")
    period: Optional[str] = Field(
        default=None, description="Reporting period, e.g. FY2023 or September 30, 2023"
    )
    confidence_score: float = Field(
        ..., ge=0.0, le=1.0, description="AI confidence score between 0.0 and 1.0"
    )
    source_snippet: Optional[str] = Field(
        default=None, description="Exact text or table snippet from the filing"
    )
    status: MetricStatus = Field(
        default=MetricStatus.AUTO_VERIFIED, description="Current metric review status"
    )
    validation_notes: Optional[str] = Field(
        default=None, description="Rule-based validation flags or notes"
    )


class AuditCreate(BaseModel):
    ticker: str = Field(..., min_length=1, max_length=10, description="Stock ticker e.g. AAPL")
    year: int = Field(..., ge=2000, le=2030, description="Filing year e.g. 2023")
    filing_type: str = Field(default="10-K", description="Document type e.g. 10-K or 10-Q")


class HumanReviewDecision(str, Enum):
    APPROVE = "APPROVE"
    # ``EDIT`` is kept for backwards compatibility. It stages corrections and
    # leaves the audit in PENDING_REVIEW; it is not an approval.
    EDIT = "EDIT"
    SAVE = "SAVE"
    REJECT = "REJECT"


class MetricReviewItem(BaseModel):
    metric_name: str
    decision: HumanReviewDecision
    corrected_value: Optional[float] = Field(
        default=None,
        allow_inf_nan=False,
        description="Auditor-corrected value. Must be a finite number.",
    )
    reviewer_notes: Optional[str] = None


class HumanReviewPayload(BaseModel):
    overall_decision: HumanReviewDecision
    metric_updates: List[MetricReviewItem] = Field(default_factory=list)
    comments: Optional[str] = None


class AuditLogResponse(BaseModel):
    id: int
    audit_id: int
    action: str
    metric_name: Optional[str] = None
    previous_value: Optional[float] = None
    new_value: Optional[float] = None
    previous_status: Optional[str] = None
    new_status: Optional[str] = None
    reviewer_id: Optional[int] = None
    reviewer_email: Optional[str] = None
    comments: Optional[str] = None
    created_at: Optional[str] = None


class DocumentResponse(BaseModel):
    id: int
    filename: str
    file_size: int
    mime_type: str
    uploaded_at: Optional[str] = None


class XBRLReconciliationItem(BaseModel):
    metric_name: str
    extracted_value: float
    xbrl_value: Optional[float] = None
    difference: Optional[float] = 0.0
    percentage_diff: Optional[float] = 0.0
    variance_percentage: Optional[float] = 0.0
    # Legacy internal status kept for existing consumers.
    status: str
    # Canonical user-facing status: MATCH, MISMATCH, NOT_COMPARABLE, UNAVAILABLE.
    canonical_status: Optional[str] = None
    display_status: Optional[str] = None
    verified: bool
    unit: Optional[str] = "USD"
    extracted_unit: Optional[str] = None
    unit_label: Optional[str] = None
    currency: Optional[str] = None
    # Comparability diagnostics. ``comparable`` is true only when the value,
    # period, unit, and scale were verified before variance was calculated.
    comparable: bool = False
    concept: Optional[str] = None
    taxonomy: Optional[str] = None
    fact_source: Optional[str] = None
    fact_type: Optional[str] = None
    reference_period_end: Optional[str] = None
    reporting_period: Optional[str] = None
    extracted_period: Optional[str] = None
    # Filing-level provenance for a matched official fact.
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    fiscal_year: Optional[int] = None
    fiscal_period: Optional[str] = None
    fiscal_period_label: Optional[str] = None
    filing_form: Optional[str] = None
    accession_number: Optional[str] = None
    filing_date: Optional[str] = None
    xbrl_unit: Optional[str] = None
    derived_from: Optional[List[str]] = None
    sign_normalised: Optional[bool] = None
    reason: Optional[str] = None
    explanation: Optional[str] = None


class XBRLReconciliationResponse(BaseModel):
    ticker: str
    year: int
    overall_accuracy_percentage: Optional[float] = None
    accuracy_method: Optional[str] = None
    total_metrics_compared: int = 0
    # Compatibility aliases for Phase 5 consumers.
    matched_metrics_count: int = 0
    items: List[XBRLReconciliationItem] = Field(default_factory=list)
    itemized_reconciliation: List[XBRLReconciliationItem] = Field(
        default_factory=list
    )
    data_available: bool = False
    source: str = "UNAVAILABLE"
    unavailable_reason: Optional[str] = None
    # Comparability metadata. A PDF is only reconciled against a verified
    # reference company and reporting period.
    comparison_allowed: bool = False
    comparison_status: str = "UNAVAILABLE"
    verification_status: str = "UNAVAILABLE"
    verification_source: Optional[str] = None
    reference_company: Optional[str] = None
    reference_company_official: Optional[str] = None
    reference_ticker: Optional[str] = None
    reference_year: Optional[int] = None
    reference_cik: Optional[str] = None
    reference_period_end: Optional[str] = None
    reference_period_type: Optional[str] = None
    reference_period_months: Optional[int] = None
    reference_currency: Optional[str] = None
    reference_source: Optional[str] = None
    document_company_name: Optional[str] = None
    # Verified SEC identity aliases (all None unless verification succeeded).
    verified_company_name: Optional[str] = None
    verified_ticker: Optional[str] = None
    verified_cik: Optional[str] = None
    # Reason the live SEC request failed when an offline cached snapshot was
    # used instead. Never set for live results.
    live_fetch_error: Optional[str] = None


class DocumentIdentity(BaseModel):
    """Company and reporting identity extracted from an uploaded PDF."""

    company_name: Optional[str] = None
    entity_id: Optional[str] = None
    cik: Optional[str] = None
    ticker: Optional[str] = None
    # Provenance of the identity fields. "DOCUMENT" means the value was
    # printed in the PDF; "SEC_RESOLVED" means it was resolved from the
    # verified SEC registrant and is not document-extracted.
    ticker_source: Optional[str] = None
    cik_source: Optional[str] = None
    reporting_year: Optional[int] = None
    period_end: Optional[str] = None
    period_end_raw: Optional[str] = None
    period_type: Optional[str] = None
    period_months: Optional[int] = None
    currency: Optional[str] = None
    # Presentation scale stated by the document, e.g. "millions" or "thousands".
    scale: Optional[str] = None
    reference_ticker: Optional[str] = None
    reference_year: Optional[int] = None
    reference_cik: Optional[str] = None
    reference_company: Optional[str] = None
    reference_source: str = "UNAVAILABLE"
    comparison_allowed: bool = False
    unavailable_reason: Optional[str] = None


class AuditResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    ticker: str
    year: int
    filing_type: str
    status: AuditStatus
    requires_human_review: bool
    confidence_overall: float
    # How the extraction confidence was produced. It is a rule-based document
    # parsing signal, not a financial-correctness or SEC-accuracy score.
    confidence_method: str = "rule_based_document_extraction_v1"
    xbrl_accuracy: Optional[float] = None
    document_id: Optional[int] = None
    document_filename: Optional[str] = None
    document_page_count: Optional[int] = None
    document_text_preview: Optional[str] = None
    document_identity: Optional[DocumentIdentity] = None
    metrics: List[ExtractedMetric] = Field(default_factory=list)
    logs: List[AuditLogResponse] = Field(default_factory=list)
    created_at: Optional[datetime] = None
    reviewed_at: Optional[datetime] = None
    reviewer_id: Optional[int] = None
