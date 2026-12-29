import React, { useState, useEffect } from 'react'
import { useSearchParams, useNavigate } from 'react-router-dom'
import {
  Check,
  XCircle,
  ShieldAlert,
  CheckCircle2,
  Loader2,
  ArrowLeft,
  AlertCircle,
  FileText,
  History,
  Scale,
  Award,
  FileDown,
  FileSpreadsheet,
  Save,
  ShieldCheck,
  Ban,
} from 'lucide-react'
import { api } from '../services/api'
import MetricCard from '../components/audit/MetricCard'
import ReviewModal from '../components/audit/ReviewModal'
import {
  buildApprovePayload,
  buildRejectPayload,
  buildSaveCorrectionsBatchPayload,
  buildSaveCorrectionsPayload,
} from '../utils/review'
import { statusLabel } from '../utils/status'
import { saveBlob } from '../utils/download'
import { formatLocalTimestamp } from '../utils/time'

const formatXbrlValue = (value, unit) => {
  if (value === null || value === undefined || Number.isNaN(Number(value))) {
    return '—'
  }
  const numeric = Number(value)
  const unitText = typeof unit === 'string' ? unit.toLowerCase() : ''
  const isPerShare = unitText.includes('/share') || unitText.includes('per share')
  const isShareCount = !isPerShare && unitText.includes('share')
  if (isShareCount) {
    return numeric.toLocaleString(undefined, { maximumFractionDigits: 2 })
  }
  if (isPerShare) return `$${numeric.toFixed(2)}`
  if (Math.abs(numeric) >= 1e9) return `$${(numeric / 1e9).toFixed(2)}B`
  if (Math.abs(numeric) >= 1e6) return `$${(numeric / 1e6).toFixed(2)}M`
  return `$${numeric.toLocaleString()}`
}

// Generic cover-page placeholders must never be rendered as a verified ticker.
const PLACEHOLDER_TICKERS = new Set([
  'NAME',
  'COMPANY',
  'CORPORATION',
  'CORP',
  'INC',
  'LTD',
  'TICKER',
  'SYMBOL',
  'STOCK',
  'EXCHANGE',
  'MARKET',
  'ISSUER',
  'REGISTRANT',
  'SECURITY',
  'COMMON',
  'CLASS',
  'SHARES',
  'SHARE',
  'NONE',
  'NULL',
  'TBD',
  'NA',
])

const safeTicker = (value) => {
  if (value === null || value === undefined) return null
  const cleaned = String(value).trim()
  if (!cleaned) return null
  return PLACEHOLDER_TICKERS.has(cleaned.toUpperCase()) ? null : cleaned
}

const canonicalItemStatus = (item) => {
  const direct = item?.canonical_status || item?.display_status
  if (direct) return direct
  const legacy = item?.status
  if (legacy === 'EXACT_MATCH' || legacy === 'WITHIN_TOLERANCE') return 'MATCH'
  if (legacy === 'MINOR_DISCREPANCY' || legacy === 'DISCREPANCY') return 'MISMATCH'
  if (legacy === 'NOT_COMPARABLE') return 'NOT_COMPARABLE'
  if (legacy === 'NO_XBRL_REFERENCE') return 'UNAVAILABLE'
  if (['MATCH', 'MISMATCH', 'NOT_COMPARABLE', 'UNAVAILABLE'].includes(legacy)) {
    return legacy
  }
  return 'UNAVAILABLE'
}

const itemStatusClasses = {
  MATCH: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  MISMATCH: 'bg-red-50 text-red-700 border-red-200',
  NOT_COMPARABLE: 'bg-amber-50 text-amber-800 border-amber-200',
  UNAVAILABLE: 'bg-slate-100 text-slate-600 border-slate-300 border-dashed',
}

const itemRowClasses = {
  MATCH: 'hover:bg-slate-50',
  MISMATCH: 'bg-red-50/40 hover:bg-red-50/70',
  NOT_COMPARABLE: 'bg-amber-50/30 hover:bg-amber-50/60',
  UNAVAILABLE: 'bg-slate-50/80 hover:bg-slate-100/80',
}

const itemExplanation = (item) => {
  if (item?.explanation) return item.explanation
  if (item?.reason) return item.reason
  const canonical = canonicalItemStatus(item)
  if (canonical === 'MATCH') {
    return 'Extracted PDF value matches the SEC XBRL fact within tolerance.'
  }
  if (canonical === 'MISMATCH') {
    return 'Extracted PDF value differs from the SEC XBRL fact.'
  }
  if (canonical === 'NOT_COMPARABLE') {
    return 'The extracted metric and SEC XBRL fact are not comparable.'
  }
  return 'No official SEC XBRL fact is available for this metric and period.'
}

const currencyFromUnit = (unit) => {
  if (!unit) return null
  const upper = String(unit).toUpperCase()
  const match = upper.match(/\b(USD|EUR|GBP|JPY|CAD|AUD|CHF|CNY|INR)\b/)
  return match ? match[1] : null
}

const itemUnitLabel = (item) =>
  item?.unit_label ||
  item?.xbrl_unit ||
  item?.extracted_unit ||
  item?.unit ||
  null

const itemCurrency = (item) =>
  item?.currency || currencyFromUnit(item?.xbrl_unit || item?.unit)

const formatFactSource = (source) => {
  if (!source) return null
  if (source === 'SEC_EDGAR_LIVE' || source === 'SEC_EDGAR') return 'SEC EDGAR (live)'
  if (source === 'SEC_EDGAR_CACHED' || source === 'SEC_EDGAR_CURATED') {
    return 'Cached snapshot (not live)'
  }
  return source
}

const formatVariance = (value) => {
  if (value === null || value === undefined || Number.isNaN(Number(value))) {
    return 'Not scored'
  }
  return `${Number(value).toFixed(2)}%`
}

const formatExtractionConfidence = (value) => {
  if (value === null || value === undefined || Number.isNaN(Number(value))) {
    return 'Not recorded'
  }
  return `${Math.round(Number(value) * 100)}%`
}

const formatAccuracy = (value) => {
  if (value === null || value === undefined || Number.isNaN(Number(value))) {
    return null
  }
  return `${value}%`
}

const formatLongDate = (value) => {
  if (!value) return '—'
  const parsed = new Date(`${value}T00:00:00Z`)
  if (Number.isNaN(parsed.getTime())) return value
  return parsed.toLocaleDateString('en-US', {
    year: 'numeric',
    month: 'long',
    day: 'numeric',
    timeZone: 'UTC',
  })
}

const identityValue = (value) => {
  if (value === null || value === undefined || value === '') return 'Not found in document'
  return value
}

// Human-readable verification state. These labels deliberately avoid showing a
// percentage when there is no verified reference to compare against.
const verificationLabel = (report) => {
  if (!report) return { text: 'Unavailable', tone: 'neutral' }
  const status = report.comparison_status || report.verification_status
  if (report.verification_status === 'NAME_MISMATCH') {
    return { text: 'Company name mismatch', tone: 'warning' }
  }
  if (status === 'AVAILABLE' && report.overall_accuracy_percentage != null) {
    // Verification confirms identity; the accuracy figure belongs to the
    // reconciliation section, so the two are not combined into one score.
    return { text: 'Verified', tone: 'success' }
  }
  if (status === 'PERIOD_MISMATCH') return { text: 'Period mismatch', tone: 'warning' }
  if (status === 'NOT_AVAILABLE') return { text: 'SEC data unavailable', tone: 'neutral' }
  if (status === 'NOT_COMPARABLE') return { text: 'Not comparable', tone: 'neutral' }
  if (report.data_available) return { text: 'Available', tone: 'success' }
  return { text: 'Unavailable', tone: 'neutral' }
}

const verificationSourceLabel = (source) => {
  if (!source) return null
  if (source === 'SEC_EDGAR_LIVE' || source === 'SEC_EDGAR') {
    return 'SEC EDGAR (live company facts API)'
  }
  if (source === 'SEC_EDGAR_CACHED' || source === 'SEC_EDGAR_CURATED') {
    return 'SEC EDGAR (cached snapshot — not live)'
  }
  return source
}

const toneClasses = {
  success: 'text-emerald-700 bg-emerald-50 border-emerald-200',
  warning: 'text-amber-800 bg-amber-50 border-amber-200',
  neutral: 'text-slate-600 bg-slate-50 border-slate-200',
}

export default function AuditReviewPage() {
  const [searchParams] = useSearchParams()
  const navigate = useNavigate()
  const auditId = searchParams.get('id')

  const [audit, setAudit] = useState(null)
  const [metrics, setMetrics] = useState([])
  const [logs, setLogs] = useState([])
  const [xbrlReport, setXbrlReport] = useState(null)
  const [xbrlError, setXbrlError] = useState('')
  // 'extraction' | 'verification' | 'reconciliation' | 'logs'
  const [viewTab, setViewTab] = useState('extraction')
  const [loading, setLoading] = useState(true)
  const [submitting, setSubmitting] = useState(false)
  const [reviewerComments, setReviewerComments] = useState('')
  const [error, setError] = useState('')
  const [successMsg, setSuccessMsg] = useState('')

  const [selectedMetric, setSelectedMetric] = useState(null)
  const [isModalOpen, setIsModalOpen] = useState(false)

  const [exporting, setExporting] = useState(null)
  const [exportError, setExportError] = useState('')

  const [approveConfirmOpen, setApproveConfirmOpen] = useState(false)
  const [rejectOpen, setRejectOpen] = useState(false)
  const [rejectReason, setRejectReason] = useState('')
  const [decisionError, setDecisionError] = useState('')

  useEffect(() => {
    async function fetchAuditData() {
      setLoading(true)
      setError('')
      try {
        let data
        if (auditId) {
          data = await api.audit.get(auditId)
        } else {
          data = await api.audit.getSample()
        }
        setAudit(data)
        setMetrics(data.metrics || [])
        setLogs(data.logs || [])

        // Fetch the reconciliation report. Its presence is what authorises any
        // accuracy percentage; a stored legacy value is never used as a proxy.
        try {
          setXbrlError('')
          const xbrl = await api.audit.getXbrlReconciliation(data.id)
          setXbrlReport(xbrl)
        } catch (e) {
          console.warn('XBRL report fetch error:', e)
          setXbrlReport(null)
          setXbrlError(
            e?.message ||
              'The reconciliation service could not be reached. No accuracy score is available.',
          )
        }
      } catch (err) {
        setError(err.message || 'Failed to fetch audit data.')
      } finally {
        setLoading(false)
      }
    }
    fetchAuditData()
  }, [auditId])

  const handleEditClick = (metric) => {
    setSelectedMetric(metric)
    setIsModalOpen(true)
  }

  const applyUpdatedAudit = (updated, message) => {
    setAudit(updated)
    setMetrics(updated.metrics || [])
    setLogs(updated.logs || [])
    if (message) setSuccessMsg(message)
  }

  const handleSaveMetric = async (updatedMetric) => {
    if (!audit || submitting) return null
    setSubmitting(true)
    setError('')
    setSuccessMsg('')
    try {
      const payload = buildSaveCorrectionsPayload(
        updatedMetric,
        updatedMetric.validation_notes,
        reviewerComments,
      )
      const updated = await api.audit.submitReview(audit.id, payload)
      applyUpdatedAudit(
        updated,
        `Correction for ${updatedMetric.name} saved. The filing remains pending review.`,
      )
      return updated
    } catch (err) {
      setError(err.message || 'Failed to save the correction.')
      throw err
    } finally {
      setSubmitting(false)
    }
  }

  const handleSaveCorrections = async () => {
    if (!audit || submitting) return
    setSubmitting(true)
    setError('')
    setDecisionError('')
    setSuccessMsg('')
    try {
      const updated = await api.audit.submitReview(
        audit.id,
        buildSaveCorrectionsBatchPayload(metrics, reviewerComments),
      )
      applyUpdatedAudit(
        updated,
        'Corrections saved. The filing remains pending final review.',
      )
    } catch (err) {
      setDecisionError(err.message || 'The corrections could not be saved.')
    } finally {
      setSubmitting(false)
    }
  }

  const handleApprove = () => {
    if (!audit || submitting) return
    setDecisionError('')
    setApproveConfirmOpen(true)
  }

  const confirmApprove = async () => {
    if (!audit || submitting) return
    setSubmitting(true)
    setError('')
    setDecisionError('')
    setSuccessMsg('')
    try {
      const updated = await api.audit.submitReview(
        audit.id,
        buildApprovePayload(metrics, reviewerComments),
      )
      applyUpdatedAudit(
        updated,
        'Audit approved successfully! Changes recorded in the append-only audit log.',
      )
      setApproveConfirmOpen(false)
    } catch (err) {
      setDecisionError(err.message || 'Failed to submit review.')
    } finally {
      setSubmitting(false)
    }
  }

  const handleReject = () => {
    if (!audit || submitting) return
    setDecisionError('')
    setRejectReason('')
    setRejectOpen(true)
  }

  const confirmReject = async () => {
    if (!audit || submitting) return
    setDecisionError('')
    setError('')
    setSuccessMsg('')
    let payload
    try {
      payload = buildRejectPayload(rejectReason)
    } catch (err) {
      setDecisionError(err.message)
      return
    }

    setSubmitting(true)
    try {
      const updated = await api.audit.submitReview(audit.id, payload)
      applyUpdatedAudit(
        updated,
        'Filing has been marked as REJECTED in the audit trail.',
      )
      setRejectOpen(false)
    } catch (err) {
      setDecisionError(err.message || 'Failed to reject filing.')
    } finally {
      setSubmitting(false)
    }
  }

  const handleExport = async (format) => {
    if (!audit || exporting) return
    setExporting(format)
    setExportError('')
    try {
      const { blob, filename } =
        format === 'pdf'
          ? await api.audit.exportPdf(audit.id)
          : await api.audit.exportCsv(audit.id)
      saveBlob(blob, filename)
    } catch (err) {
      setExportError(err.message || 'The report could not be generated.')
    } finally {
      setExporting(null)
    }
  }

  if (loading) {
    return (
      <div className="py-20 flex flex-col items-center justify-center space-y-3">
        <Loader2 className="w-8 h-8 text-brand-600 animate-spin" />
        <p className="text-sm text-slate-500 font-medium">Loading filing audit and metrics...</p>
      </div>
    )
  }

  if (error && !audit) {
    return (
      <div className="max-w-xl mx-auto py-12 text-center space-y-4">
        <div className="inline-flex p-3 bg-red-50 text-red-600 rounded-full">
          <AlertCircle className="w-8 h-8" />
        </div>
        <h2 className="text-lg font-bold text-slate-900">Failed to Load Audit</h2>
        <p className="text-sm text-slate-500">{error}</p>
        <button
          onClick={() => navigate('/audit/new')}
          className="inline-flex items-center space-x-2 px-4 py-2 bg-brand-600 text-white rounded-lg text-sm font-semibold"
        >
          <ArrowLeft className="w-4 h-4" />
          <span>Start a New Audit</span>
        </button>
      </div>
    )
  }

  const flaggedCount = metrics.filter((m) => m.status === 'FLAGGED').length
  const isApproved = audit?.status === 'APPROVED' || audit?.status === 'COMPLETED'
  const isRejected = audit?.status === 'REJECTED'
  const canDecide = Boolean(audit) && !isApproved && !isRejected
  // The backend excludes flagged metrics and metrics rejected during review, so
  // the preview count mirrors that rule (logs are the authority for rejections).
  const rejectedMetricNames = new Set(
    logs.filter((log) => log.action === 'METRIC_REJECTED').map((log) => log.metric_name),
  )
  const exportableCount = metrics.filter(
    (m) => m.status !== 'FLAGGED' && !rejectedMetricNames.has(m.name),
  ).length
  const isPartialApproval = exportableCount < metrics.length
  const canExport = exportableCount > 0

  const documentIdentity = audit?.document_identity
  const hasDocumentIdentity = Boolean(documentIdentity)
  // A PDF is described by its own identity. When the document does not state a
  // company or year, the UI says so instead of borrowing the stored ticker or a
  // default company.
  const auditCompanyName = hasDocumentIdentity
    ? documentIdentity?.company_name || 'Not found in document'
    : safeTicker(audit?.ticker) || 'Company not identified'
  const auditYear = hasDocumentIdentity
    ? documentIdentity?.reporting_year
    : audit?.year
  const auditPeriodLabel = auditYear ? auditYear : 'Year not identified'
  const documentTicker = safeTicker(documentIdentity?.ticker)
  const tickerSourceLabel = documentTicker
    ? 'Printed in document'
    : documentIdentity?.ticker_source === 'SEC_RESOLVED'
      ? 'Resolved from verified SEC registrant'
      : null
  const cikSourceLabel = documentIdentity?.cik
    ? 'Printed in document'
    : documentIdentity?.cik_source === 'SEC_RESOLVED'
      ? 'Resolved from verified SEC registrant'
      : null

  const accuracy = formatAccuracy(xbrlReport?.overall_accuracy_percentage)
  const verification = verificationLabel(xbrlReport)
  const reconciliationAvailable =
    xbrlReport?.comparison_status === 'AVAILABLE' &&
    xbrlReport?.overall_accuracy_percentage != null
  const referenceVerified =
    xbrlReport?.comparison_allowed === true &&
    Boolean(xbrlReport?.reference_cik) &&
    xbrlReport?.verification_status !== 'NAME_MISMATCH'
  const verifiedCompany =
    xbrlReport?.verified_company_name ||
    xbrlReport?.reference_company_official ||
    xbrlReport?.reference_company ||
    null
  const verifiedTicker = safeTicker(
    xbrlReport?.verified_ticker || xbrlReport?.reference_ticker,
  )
  const verifiedCik = xbrlReport?.verified_cik || xbrlReport?.reference_cik || null
  const verificationSource =
    verificationSourceLabel(xbrlReport?.verification_source) ||
    verificationSourceLabel(xbrlReport?.source)
  const unavailableReason =
    xbrlReport?.unavailable_reason ||
    'No verified SEC reference company and reporting period were identified for this document.'

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <div className="flex items-center space-x-3 flex-wrap gap-y-1">
            <h1 className="text-2xl font-bold text-slate-900">
              Audit Review: {auditCompanyName} ({auditPeriodLabel} {audit?.filing_type})
            </h1>
            {audit?.status === 'PENDING_REVIEW' && (
              <span className="bg-amber-100 text-amber-800 text-xs font-bold px-2.5 py-1 rounded-full border border-amber-200">
                {statusLabel('PENDING_REVIEW')}
              </span>
            )}
            {isApproved && (
              <span className="bg-emerald-100 text-emerald-800 text-xs font-bold px-2.5 py-1 rounded-full border border-emerald-200 flex items-center space-x-1">
                <CheckCircle2 className="w-3.5 h-3.5" />
                <span>{statusLabel(audit?.status)}</span>
              </span>
            )}
            {isRejected && (
              <span className="bg-red-100 text-red-800 text-xs font-bold px-2.5 py-1 rounded-full border border-red-200">
                {statusLabel('REJECTED')}
              </span>
            )}
          </div>
          <div className="flex items-center space-x-3 text-xs text-slate-500 mt-1 flex-wrap">
            <span>Audit #{audit?.id}</span>
            <span>•</span>
            <span
              className="flex items-center space-x-1"
              title="Rule-based document parsing confidence. It measures how reliably the values were read from the PDF, not whether they are financially correct."
            >
              <Scale className="w-3.5 h-3.5 text-brand-600" />
              <span>Extraction confidence: {formatExtractionConfidence(audit?.confidence_overall)}</span>
            </span>
            <span>•</span>
            <span
              className={`flex items-center space-x-1 font-semibold px-2 py-0.5 rounded border ${toneClasses[verification.tone]}`}
            >
              <Award className="w-3.5 h-3.5" />
              <span>SEC verification: {verification.text}</span>
            </span>
            {audit?.document_filename && (
              <>
                <span>•</span>
                <span className="flex items-center space-x-1 text-slate-600 font-medium">
                  <FileText className="w-3.5 h-3.5" />
                  <span>Document: {audit.document_filename}</span>
                </span>
              </>
            )}
          </div>
        </div>

        <div className="flex items-center space-x-3">
          {!isApproved && !isRejected ? (
            <>
              <button
                onClick={handleReject}
                disabled={submitting}
                className="inline-flex items-center space-x-1.5 px-4 py-2 border border-slate-300 rounded-lg text-sm font-medium text-slate-700 bg-white hover:bg-red-50 hover:text-red-700 transition-colors disabled:opacity-50"
              >
                <XCircle className="w-4 h-4 text-red-500" />
                <span>Reject Filing</span>
              </button>
              <button
                onClick={handleApprove}
                disabled={submitting}
                className="inline-flex items-center space-x-1.5 px-4 py-2 border border-transparent rounded-lg text-sm font-semibold text-white bg-emerald-600 hover:bg-emerald-700 shadow-sm transition-colors disabled:opacity-50"
              >
                {submitting ? <Loader2 className="w-4 h-4 animate-spin" /> : <Check className="w-4 h-4" />}
                <span>Approve & Finalize</span>
              </button>
            </>
          ) : (
            <button
              onClick={() => navigate('/history')}
              className="inline-flex items-center space-x-1.5 px-4 py-2 border border-slate-300 rounded-lg text-sm font-medium text-slate-700 bg-white hover:bg-slate-50"
            >
              <span>Back to History</span>
            </button>
          )}
        </div>
      </div>

      {successMsg && (
        <div className="p-4 bg-emerald-50 border border-emerald-200 rounded-xl flex items-center space-x-3 text-emerald-900 shadow-xs">
          <CheckCircle2 className="w-5 h-5 text-emerald-600 shrink-0" />
          <div className="text-sm font-semibold">{successMsg}</div>
        </div>
      )}

      {error && audit && (
        <div className="p-4 bg-red-50 border border-red-200 rounded-xl flex items-start space-x-3 text-red-900 shadow-xs">
          <AlertCircle className="w-5 h-5 text-red-600 mt-0.5 shrink-0" />
          <div className="text-sm">
            <p className="font-bold">Action could not be completed</p>
            <p className="text-red-800 mt-0.5">{error}</p>
          </div>
        </div>
      )}

      {isApproved && (
        <div className="bg-white border border-slate-200 rounded-xl shadow-sm p-5">
          <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
            <div className="space-y-1.5">
              <h2 className="text-sm font-bold text-slate-900 uppercase tracking-wider flex items-center space-x-1.5">
                <FileDown className="w-4 h-4 text-brand-600" />
                <span>Export approved report</span>
              </h2>
              <p className="text-sm text-slate-600">
                Share the signed-off figures with management as a PDF report or an
                Excel-ready CSV spreadsheet.
              </p>
              {isPartialApproval ? (
                <p className="inline-block text-xs font-semibold text-amber-800 bg-amber-50 border border-amber-200 rounded-lg px-2.5 py-1">
                  Partially approved: {exportableCount} of {metrics.length} metrics
                  will be exported and the report is labelled as partial.
                </p>
              ) : (
                <p className="inline-block text-xs font-semibold text-emerald-800 bg-emerald-50 border border-emerald-200 rounded-lg px-2.5 py-1">
                  All {metrics.length} approved metrics will be exported.
                </p>
              )}
              {!canExport && (
                <p className="text-xs font-semibold text-red-700">
                  No approved values are available to export yet.
                </p>
              )}
            </div>

            <div className="flex flex-col sm:flex-row gap-2 shrink-0">
              <button
                type="button"
                onClick={() => handleExport('pdf')}
                disabled={!canExport || exporting !== null}
                className="inline-flex items-center justify-center space-x-1.5 px-4 py-2 rounded-lg text-sm font-semibold text-white bg-brand-600 hover:bg-brand-700 shadow-sm transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
              >
                {exporting === 'pdf' ? (
                  <Loader2 className="w-4 h-4 animate-spin" />
                ) : (
                  <FileDown className="w-4 h-4" />
                )}
                <span>Download PDF</span>
              </button>
              <button
                type="button"
                onClick={() => handleExport('csv')}
                disabled={!canExport || exporting !== null}
                className="inline-flex items-center justify-center space-x-1.5 px-4 py-2 rounded-lg text-sm font-semibold text-slate-700 bg-white border border-slate-300 hover:bg-slate-50 transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
              >
                {exporting === 'csv' ? (
                  <Loader2 className="w-4 h-4 animate-spin" />
                ) : (
                  <FileSpreadsheet className="w-4 h-4 text-emerald-600" />
                )}
                <span>Download CSV</span>
              </button>
            </div>
          </div>

          {exportError && (
            <div className="mt-3 p-3 bg-red-50 border border-red-200 rounded-lg flex items-start space-x-2 text-xs text-red-800">
              <AlertCircle className="w-4 h-4 text-red-600 mt-0.5 shrink-0" />
              <span>{exportError}</span>
            </div>
          )}
        </div>
      )}

      {audit?.document_filename && (
        <div className="bg-white border border-slate-200 rounded-xl shadow-sm overflow-hidden">
          <div className="px-5 py-3 flex flex-wrap items-center gap-x-4 gap-y-1 bg-slate-50 border-b border-slate-200">
            <span className="flex items-center space-x-1.5 text-sm font-semibold text-slate-800">
              <FileText className="w-4 h-4 text-brand-600" />
              <span>{audit.document_filename}</span>
            </span>
            {audit.document_page_count !== null &&
              audit.document_page_count !== undefined && (
                <span className="text-xs text-slate-500">
                  {audit.document_page_count} page(s)
                </span>
              )}
            <span className="text-xs text-slate-400">Extracted from uploaded PDF</span>
          </div>
          {audit.document_text_preview && (
            <details className="px-5 py-3">
              <summary className="cursor-pointer text-xs font-semibold text-brand-700">
                View extracted text preview
              </summary>
              <pre className="mt-2 max-h-56 overflow-auto whitespace-pre-wrap rounded-lg border border-slate-200 bg-slate-50 p-3 text-[11px] leading-relaxed text-slate-700">
                {audit.document_text_preview}
              </pre>
            </details>
          )}
        </div>
      )}

      {audit?.status === 'PENDING_REVIEW' && flaggedCount > 0 && (
        <div className="p-4 bg-amber-50 border border-amber-200 rounded-xl flex items-start space-x-3 text-amber-900 shadow-xs">
          <ShieldAlert className="w-5 h-5 text-amber-600 mt-0.5 shrink-0" />
          <div className="text-sm">
            <p className="font-bold">Human Review Checkpoint Active</p>
            <p className="text-amber-800 mt-0.5">
              {flaggedCount} metric(s) have extraction confidence below 85% or triggered an accounting equation variance. Click <strong>Modify</strong> to inspect the filing snippet and adjust values before approving.
            </p>
          </div>
        </div>
      )}

      {/* Three separated review sections plus the append-only trail. */}
      <div className="flex border-b border-slate-200 flex-wrap">
        <button
          type="button"
          onClick={() => setViewTab('extraction')}
          className={`pb-2.5 px-4 font-semibold text-sm border-b-2 transition-colors ${
            viewTab === 'extraction'
              ? 'border-brand-600 text-brand-600'
              : 'border-transparent text-slate-500 hover:text-slate-700'
          }`}
        >
          A. Extraction Results ({metrics.length})
        </button>
        <button
          type="button"
          onClick={() => setViewTab('verification')}
          className={`pb-2.5 px-4 font-semibold text-sm border-b-2 transition-colors flex items-center space-x-1.5 ${
            viewTab === 'verification'
              ? 'border-brand-600 text-brand-600'
              : 'border-transparent text-slate-500 hover:text-slate-700'
          }`}
        >
          <Scale className="w-4 h-4" />
          <span>B. External Verification</span>
        </button>
        <button
          type="button"
          onClick={() => setViewTab('reconciliation')}
          className={`pb-2.5 px-4 font-semibold text-sm border-b-2 transition-colors flex items-center space-x-1.5 ${
            viewTab === 'reconciliation'
              ? 'border-brand-600 text-brand-600'
              : 'border-transparent text-slate-500 hover:text-slate-700'
          }`}
        >
          <Award className="w-4 h-4" />
          <span>C. Financial Reconciliation</span>
        </button>
        <button
          type="button"
          onClick={() => setViewTab('decision')}
          className={`pb-2.5 px-4 font-semibold text-sm border-b-2 transition-colors flex items-center space-x-1.5 ${
            viewTab === 'decision'
              ? 'border-brand-600 text-brand-600'
              : 'border-transparent text-slate-500 hover:text-slate-700'
          }`}
        >
          <ShieldCheck className="w-4 h-4" />
          <span>D. Auditor Decision</span>
        </button>
        <button
          type="button"
          onClick={() => setViewTab('logs')}
          className={`pb-2.5 px-4 font-semibold text-sm border-b-2 transition-colors flex items-center space-x-1.5 ${
            viewTab === 'logs'
              ? 'border-brand-600 text-brand-600'
              : 'border-transparent text-slate-500 hover:text-slate-700'
          }`}
        >
          <History className="w-4 h-4" />
          <span>E. Append-Only Audit Trail ({logs.length})</span>
        </button>
      </div>

      {/* ---------------------- A. Extraction Results ---------------------- */}
      {viewTab === 'extraction' && (
        <div className="space-y-4">
          <div className="bg-white border border-slate-200 rounded-xl shadow-sm p-5 space-y-3">
            <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
              <div>
                <h2 className="text-sm font-bold text-slate-900 uppercase tracking-wider">
                  A. Extraction Results
                </h2>
                <p className="text-xs text-slate-500">
                  Values read directly from the uploaded PDF. The document is the source of truth.
                </p>
              </div>
              <span className="inline-flex items-center space-x-1.5 text-sm font-bold text-brand-700 bg-brand-50 border border-brand-200 px-3 py-1 rounded-full">
                <Scale className="w-4 h-4" />
                <span>Extraction confidence: {formatExtractionConfidence(audit?.confidence_overall)}</span>
              </span>
            </div>
            <p className="text-xs text-slate-600 leading-relaxed">
              Extraction confidence measures how reliably the parser recognised a
              financial-statement line (rule-based method:{' '}
              <span className="font-mono text-[11px]">{audit?.confidence_method || 'rule_based_document_extraction_v1'}</span>).
              It is <strong>not</strong> a financial-correctness score and does not depend on
              whether an SEC reference is available.
            </p>
          </div>

          <div className="bg-white border border-slate-200 rounded-xl shadow-sm p-5">
            <h3 className="text-sm font-bold text-slate-900 uppercase tracking-wider mb-3">
              Company and reporting identity
            </h3>
            <dl className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-x-6 gap-y-3 text-sm">
              <div>
                <dt className="text-xs font-semibold text-slate-500 uppercase tracking-wider">Company name</dt>
                <dd className="text-slate-900 font-medium">{identityValue(documentIdentity?.company_name)}</dd>
              </div>
              <div>
                <dt className="text-xs font-semibold text-slate-500 uppercase tracking-wider">Entity ID</dt>
                <dd className="text-slate-900 font-medium">{identityValue(documentIdentity?.entity_id)}</dd>
              </div>
              <div>
                <dt className="text-xs font-semibold text-slate-500 uppercase tracking-wider">Ticker in document</dt>
                <dd className="text-slate-900 font-medium">
                  {identityValue(documentTicker)}
                  {tickerSourceLabel && (
                    <span className="block text-[11px] font-normal text-slate-500">
                      {tickerSourceLabel}
                    </span>
                  )}
                </dd>
              </div>
              <div>
                <dt className="text-xs font-semibold text-slate-500 uppercase tracking-wider">SEC CIK in document</dt>
                <dd className="text-slate-900 font-medium">
                  {identityValue(documentIdentity?.cik)}
                  {cikSourceLabel && (
                    <span className="block text-[11px] font-normal text-slate-500">
                      {cikSourceLabel}
                    </span>
                  )}
                </dd>
              </div>
              <div>
                <dt className="text-xs font-semibold text-slate-500 uppercase tracking-wider">Reporting year</dt>
                <dd className="text-slate-900 font-medium">{identityValue(documentIdentity?.reporting_year)}</dd>
              </div>
              <div>
                <dt className="text-xs font-semibold text-slate-500 uppercase tracking-wider">Period end</dt>
                <dd className="text-slate-900 font-medium">
                  {documentIdentity?.period_end || identityValue(documentIdentity?.period_end_raw)}
                </dd>
              </div>
              <div>
                <dt className="text-xs font-semibold text-slate-500 uppercase tracking-wider">Currency</dt>
                <dd className="text-slate-900 font-medium">{identityValue(documentIdentity?.currency)}</dd>
              </div>
              <div>
                <dt className="text-xs font-semibold text-slate-500 uppercase tracking-wider">Presentation scale</dt>
                <dd className="text-slate-900 font-medium">{identityValue(documentIdentity?.scale)}</dd>
              </div>
            </dl>
          </div>

          {metrics.length === 0 && (
            <div className="bg-white border border-slate-200 rounded-xl p-8 text-center text-sm text-slate-500">
              No financial metrics were extracted for this filing.
            </div>
          )}

          <div className="space-y-3">
            {metrics.map((metric, idx) => (
              <MetricCard
                key={idx}
                metric={metric}
                onEdit={isApproved || isRejected ? undefined : handleEditClick}
              />
            ))}
          </div>

          {!isApproved && !isRejected && (
            <div className="bg-slate-50 border border-slate-200 rounded-xl p-4 text-xs text-slate-600">
              Editing a value opens a correction dialog. Every correction is
              saved immediately with a mandatory reason and recorded in the
              append-only trail.
            </div>
          )}
        </div>
      )}

      {/* ---------------------- B. External Verification ---------------------- */}
      {viewTab === 'verification' && (
        <div className="space-y-4">
          <div className="bg-white border border-slate-200 rounded-xl shadow-sm overflow-hidden">
            <div className="px-6 py-4 border-b border-slate-200 bg-slate-50 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
              <div>
                <h2 className="text-sm font-bold text-slate-900 uppercase tracking-wider">
                  B. External Verification
                </h2>
                <p className="text-xs text-slate-500">
                  Does the document match a real SEC registrant for the same reporting period?
                </p>
              </div>
              <span className={`text-sm font-bold px-3 py-1 rounded-full border ${toneClasses[verification.tone]}`}>
                {verification.text}
              </span>
            </div>

            {referenceVerified ? (
              <div className="p-6 space-y-4">
                <p className="text-sm text-slate-700 leading-relaxed">
                  The document was matched to a real SEC registrant using its
                  official CIK and company facts. Verification confirms
                  <em> which company and period</em> this document belongs to;
                  it is not itself an accuracy score.
                </p>
                <dl className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-x-6 gap-y-3 text-sm">
                  <div>
                    <dt className="text-xs font-semibold text-slate-500 uppercase tracking-wider">Verified company</dt>
                    <dd className="text-slate-900 font-medium">
                      {verifiedCompany || '—'}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-xs font-semibold text-slate-500 uppercase tracking-wider">Company name in document</dt>
                    <dd className="text-slate-900 font-medium">
                      {xbrlReport?.document_company_name || documentIdentity?.company_name || '—'}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-xs font-semibold text-slate-500 uppercase tracking-wider">Verified ticker</dt>
                    <dd className="text-slate-900 font-medium">{verifiedTicker || '—'}</dd>
                  </div>
                  <div>
                    <dt className="text-xs font-semibold text-slate-500 uppercase tracking-wider">Verified SEC CIK</dt>
                    <dd className="text-slate-900 font-medium font-mono text-xs">{verifiedCik || '—'}</dd>
                  </div>
                  <div>
                    <dt className="text-xs font-semibold text-slate-500 uppercase tracking-wider">Fiscal year</dt>
                    <dd className="text-slate-900 font-medium">
                      {xbrlReport?.reference_year ? `FY${xbrlReport.reference_year}` : '—'}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-xs font-semibold text-slate-500 uppercase tracking-wider">Reporting period end</dt>
                    <dd className="text-slate-900 font-medium">{formatLongDate(xbrlReport?.reference_period_end)}</dd>
                  </div>
                  <div>
                    <dt className="text-xs font-semibold text-slate-500 uppercase tracking-wider">Verification status</dt>
                    <dd className="text-slate-900 font-medium">
                      {xbrlReport?.verification_status === 'VERIFIED'
                        ? 'Verified'
                        : xbrlReport?.verification_status === 'NAME_MISMATCH'
                          ? 'Company name mismatch'
                          : xbrlReport?.verification_status === 'NOT_COMPARABLE'
                            ? 'Identity verified, period mismatch'
                            : 'Not verified'}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-xs font-semibold text-slate-500 uppercase tracking-wider">Verification source</dt>
                    <dd className="text-slate-900 font-medium">{verificationSource || '—'}</dd>
                  </div>
                  <div>
                    <dt className="text-xs font-semibold text-slate-500 uppercase tracking-wider">Reference source</dt>
                    <dd className="text-slate-900 font-medium">{xbrlReport?.reference_source || '—'}</dd>
                  </div>
                </dl>
                {xbrlReport?.comparison_status === 'PERIOD_MISMATCH' && (
                  <p className="text-xs font-semibold text-amber-800 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2">
                    The registrant was verified, but the document period does not
                    match the SEC facts. Values are not compared across periods.
                  </p>
                )}
              </div>
            ) : !xbrlReport ? (
              <div className="p-6 space-y-3">
                <div className="flex items-start space-x-3 p-3 bg-slate-50 border border-slate-200 rounded-lg text-slate-800">
                  <AlertCircle className="w-5 h-5 text-slate-500 mt-0.5 shrink-0" />
                  <div className="text-sm">
                    <p className="font-bold">External verification could not be loaded</p>
                    <p className="mt-0.5">
                      {xbrlError ||
                        'The verification service did not return a response. No verification result is implied.'}
                    </p>
                  </div>
                </div>
                <p className="text-sm text-slate-700 leading-relaxed">
                  This is a service/availability problem, not a finding that the
                  document is invalid. Retry the page or check the backend before
                  drawing any conclusion about the company identity.
                </p>
              </div>
            ) : (
              <div className="p-6 space-y-3">
                <div className="flex items-start space-x-3 p-3 bg-amber-50 border border-amber-200 rounded-lg text-amber-900">
                  <AlertCircle className="w-5 h-5 text-amber-600 mt-0.5 shrink-0" />
                  <div className="text-sm">
                    <p className="font-bold">No verified SEC reference</p>
                    <p className="mt-0.5">{unavailableReason}</p>
                  </div>
                </div>
                <p className="text-sm text-slate-700 leading-relaxed">
                  External verification was not performed because the document did not
                  identify a verified SEC registrant (ticker, CIK, or an exact company-name
                  match) with a compatible reporting period and currency. This does not
                  mean the extracted values are wrong — it means there is no legitimate
                  official reference to check them against yet.
                </p>
              </div>
            )}
          </div>

          <div className="bg-slate-50 border border-slate-200 rounded-xl p-4 text-xs text-slate-600 leading-relaxed">
            <span className="font-semibold text-slate-700">Why this is separate from reconciliation:</span>{' '}
            Verification confirms <em>which company and period</em> the document belongs to.
            Reconciliation then compares <em>individual values</em> against that reference.
            A document can be extracted correctly while external verification is unavailable.
          </div>
        </div>
      )}

      {/* ---------------------- C. Financial Reconciliation ---------------------- */}
      {viewTab === 'reconciliation' && (
        <div className="bg-white border border-slate-200 rounded-xl shadow-sm overflow-hidden">
          <div className="px-6 py-4 border-b border-slate-200 bg-slate-50 flex flex-col sm:flex-row sm:items-start sm:justify-between gap-2">
            <div>
              <h2 className="text-sm font-bold text-slate-900 uppercase tracking-wider">
                C. Financial Reconciliation
              </h2>
              <p className="text-xs text-slate-500">
                Per-metric variance against official SEC XBRL facts, only where the reference is genuinely comparable.
              </p>
            </div>
            {reconciliationAvailable ? (
              <span className="text-sm font-bold text-emerald-700 bg-emerald-50 px-3 py-1 rounded-full border border-emerald-200">
                Overall Accuracy: {accuracy}
              </span>
            ) : (
              <span className="text-sm font-bold text-slate-600 bg-slate-100 px-3 py-1 rounded-full border border-slate-200">
                Accuracy: not calculated
              </span>
            )}
          </div>

          {reconciliationAvailable && (
            <div className="px-6 py-2 bg-emerald-50/60 border-b border-emerald-100 text-[11px] text-emerald-900">
              Overall accuracy is the mean of per-metric scores across{' '}
              {xbrlReport?.total_metrics_compared} genuinely comparable metric(s)
              {' '}({xbrlReport?.accuracy_method || 'mean_of_per_metric_scores_v1'}). It is
              separate from extraction confidence and excludes unmatched metrics.
            </div>
          )}

          {!xbrlReport && (
            <div className="px-6 py-3 bg-slate-50 border-b border-slate-200 text-xs text-slate-700">
              <span className="font-semibold">Reconciliation could not be loaded.</span>{' '}
              {xbrlError || 'The accuracy score is withheld rather than showing a misleading value.'}
            </div>
          )}

          {referenceVerified && (
            <div className="px-6 py-2 bg-slate-50 border-b border-slate-200 text-xs text-slate-700 flex flex-wrap gap-x-4 gap-y-1">
              <span>
                Verified company:{' '}
                <strong className="text-slate-900">{verifiedCompany || '—'}</strong>
              </span>
              <span>
                Verified ticker:{' '}
                <strong className="text-slate-900">{verifiedTicker || '—'}</strong>
              </span>
              <span>
                Verified CIK:{' '}
                <strong className="text-slate-900 font-mono">{verifiedCik || '—'}</strong>
              </span>
            </div>
          )}

          {xbrlReport && !reconciliationAvailable && (
            <div className="px-6 py-3 bg-amber-50 border-b border-amber-200 text-xs text-amber-900">
              <span className="font-semibold">Financial reconciliation not performed.</span>{' '}
              {unavailableReason} No accuracy percentage is shown because no metric was
              genuinely comparable.
            </div>
          )}

          {xbrlReport?.live_fetch_error && (
            <div className="px-6 py-2 bg-slate-50 border-b border-slate-200 text-[11px] text-slate-600">
              Live SEC EDGAR request unavailable: {xbrlReport.live_fetch_error} The
              values shown are a labelled cached snapshot, not live data.
            </div>
          )}

          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-200 text-sm">
              <thead className="bg-slate-50 text-slate-500 font-semibold text-xs uppercase tracking-wider text-left">
                <tr>
                  <th className="px-4 py-3.5">Financial Metric</th>
                  <th className="px-4 py-3.5">Extracted PDF Value</th>
                  <th className="px-4 py-3.5">SEC XBRL Fact</th>
                  <th className="px-4 py-3.5">Concept</th>
                  <th className="px-4 py-3.5">Reporting Period</th>
                  <th className="px-4 py-3.5">Currency / Unit</th>
                  <th className="px-4 py-3.5">Variance</th>
                  <th className="px-4 py-3.5">Status</th>
                  <th className="px-4 py-3.5">Explanation</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200 bg-white font-mono text-xs">
                {(!xbrlReport?.items || xbrlReport.items.length === 0) && (
                  <tr>
                    <td
                      colSpan={9}
                      className="px-6 py-8 text-center font-sans text-slate-500"
                    >
                      No reconciliation rows are available for this filing.
                    </td>
                  </tr>
                )}
                {xbrlReport?.items?.map((item, idx) => {
                  const canonicalStatus = canonicalItemStatus(item)
                  const unitLabel = itemUnitLabel(item)
                  const currency = itemCurrency(item)
                  const explanation = itemExplanation(item)
                  const sourceLabel = formatFactSource(item.fact_source)
                  return (
                    <tr
                      key={idx}
                      className={`align-top ${itemRowClasses[canonicalStatus] || ''}`}
                    >
                      <td className="px-4 py-3.5 font-sans font-semibold text-slate-900">
                        {item.metric_name}
                      </td>
                      <td className="px-4 py-3.5 text-slate-800 font-bold">
                        {formatXbrlValue(item.extracted_value, unitLabel || item.unit)}
                      </td>
                      <td className="px-4 py-3.5 text-slate-600">
                        {formatXbrlValue(item.xbrl_value, unitLabel || item.unit)}
                        {sourceLabel && (
                          <div className="mt-1 text-[11px] font-sans font-normal text-slate-400">
                            {sourceLabel}
                          </div>
                        )}
                      </td>
                      <td className="px-4 py-3.5 font-mono text-[11px] text-slate-600 max-w-[14rem] break-words">
                        {item.concept || '—'}
                        {(item.taxonomy || item.fact_type) && (
                          <div className="mt-1 font-sans text-[11px] text-slate-400">
                            {[item.taxonomy, item.fact_type].filter(Boolean).join(' · ')}
                          </div>
                        )}
                        {item.derived_from?.length > 0 && (
                          <div className="mt-1 font-sans text-[11px] text-slate-400">
                            Derived from: {item.derived_from.join(' + ')}
                          </div>
                        )}
                        {item.sign_normalised && (
                          <div className="mt-1 font-sans text-[11px] text-slate-400">
                            Presentation sign normalised
                          </div>
                        )}
                      </td>
                      <td className="px-4 py-3.5 font-sans text-slate-600">
                        {item.reporting_period || item.reference_period_end || '—'}
                        {item.reference_period_end && (
                          <div className="mt-1 text-[11px] text-slate-400">
                            SEC period end: {item.reference_period_end}
                            {item.start_date
                              ? ` (${item.start_date} → ${item.end_date})`
                              : ' (instant)'}
                          </div>
                        )}
                        {(item.fiscal_period_label ||
                          item.filing_form ||
                          item.accession_number) && (
                          <div className="mt-1 text-[11px] text-slate-400">
                            {item.fiscal_period_label || ''}
                            {item.filing_form ? ` ${item.filing_form}` : ''}
                            {item.filing_date ? ` filed ${item.filing_date}` : ''}
                            {item.accession_number ? ` · ${item.accession_number}` : ''}
                          </div>
                        )}
                      </td>
                      <td className="px-4 py-3.5 font-sans text-slate-600">
                        <div>{currency || '—'}</div>
                        <div className="mt-1 text-[11px] text-slate-400">
                          Unit: {unitLabel || item.unit || '—'}
                        </div>
                      </td>
                      <td className="px-4 py-3.5 text-slate-500 font-sans">
                        {item.comparable ? formatVariance(item.percentage_diff) : 'Not scored'}
                      </td>
                      <td className="px-4 py-3.5 font-sans">
                        <span
                          title={`Internal status: ${item.status}`}
                          className={`px-2 py-0.5 rounded text-xs font-semibold border ${
                            itemStatusClasses[canonicalStatus] ||
                            itemStatusClasses.UNAVAILABLE
                          }`}
                        >
                          {canonicalStatus}
                        </span>
                      </td>
                      <td className="px-4 py-3.5 font-sans text-[11px] text-slate-600 max-w-xs">
                        {explanation}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* ---------------------- D. Auditor Decision ---------------------- */}
      {viewTab === 'decision' && (
        <div className="space-y-4">
          <div className="bg-white border border-slate-200 rounded-xl shadow-sm p-5">
            <h2 className="text-sm font-bold text-slate-900 uppercase tracking-wider">
              D. Auditor Decision
            </h2>
            <p className="text-xs text-slate-500 mt-1">
              No filing is approved automatically. Review the extraction,
              verification and reconciliation sections, then make a final,
              signed decision.
            </p>
            <dl className="mt-4 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 text-sm">
              <div>
                <dt className="text-xs font-semibold text-slate-500 uppercase tracking-wider">Current status</dt>
                <dd className="text-slate-900 font-semibold">{statusLabel(audit?.status)}</dd>
              </div>
              <div>
                <dt className="text-xs font-semibold text-slate-500 uppercase tracking-wider">Extraction confidence</dt>
                <dd className="text-slate-900 font-semibold">
                  {formatExtractionConfidence(audit?.confidence_overall)}
                </dd>
              </div>
              <div>
                <dt className="text-xs font-semibold text-slate-500 uppercase tracking-wider">SEC reconciliation</dt>
                <dd className="text-slate-900 font-semibold">{verification.text}</dd>
              </div>
              <div>
                <dt className="text-xs font-semibold text-slate-500 uppercase tracking-wider">Auditor corrections</dt>
                <dd className="text-slate-900 font-semibold">
                  {metrics.filter((m) => m.status === 'MANUALLY_EDITED').length}
                </dd>
              </div>
            </dl>
          </div>

          {canDecide ? (
            <div className="bg-white border border-slate-200 rounded-xl shadow-sm p-5 space-y-4">
              <div>
                <label
                  htmlFor="decision-notes"
                  className="block text-xs font-semibold text-slate-700 uppercase tracking-wider mb-1.5"
                >
                  Decision notes (permanently logged)
                </label>
                <textarea
                  id="decision-notes"
                  rows={3}
                  value={reviewerComments}
                  onChange={(e) => setReviewerComments(e.target.value)}
                  placeholder="Explain the sign-off, the corrections applied, or why the filing is rejected..."
                  className="w-full border border-slate-300 rounded-lg p-2.5 text-sm text-slate-900 focus:ring-brand-500 focus:border-brand-500"
                />
              </div>

              <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs text-slate-600">
                Corrections are saved immediately from each metric card in
                Section A, each with a mandatory reason. Approval signs off on
                the current persisted values; rejection requires a written
                reason and is final.
              </div>

              {decisionError && (
                <div className="flex items-start space-x-2 rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-red-800">
                  <AlertCircle className="w-4 h-4 mt-0.5 shrink-0 text-red-600" />
                  <span>{decisionError}</span>
                </div>
              )}

              <div className="flex flex-col sm:flex-row sm:items-center gap-2 pt-1">
                <button
                  type="button"
                  onClick={handleSaveCorrections}
                  disabled={submitting}
                  className="inline-flex items-center justify-center space-x-1.5 px-4 py-2 border border-slate-300 rounded-lg text-sm font-semibold text-slate-700 bg-white hover:bg-slate-50 transition-colors disabled:opacity-50"
                >
                  <Save className="w-4 h-4 text-brand-600" />
                  <span>Save Corrections</span>
                </button>
                <button
                  type="button"
                  onClick={handleApprove}
                  disabled={submitting}
                  className="inline-flex items-center justify-center space-x-1.5 px-4 py-2 border border-transparent rounded-lg text-sm font-semibold text-white bg-emerald-600 hover:bg-emerald-700 shadow-sm transition-colors disabled:opacity-50"
                >
                  {submitting ? (
                    <Loader2 className="w-4 h-4 animate-spin" />
                  ) : (
                    <Check className="w-4 h-4" />
                  )}
                  <span>Approve &amp; Finalize</span>
                </button>
                <button
                  type="button"
                  onClick={handleReject}
                  disabled={submitting}
                  className="inline-flex items-center justify-center space-x-1.5 px-4 py-2 border border-slate-300 rounded-lg text-sm font-medium text-slate-700 bg-white hover:bg-red-50 hover:text-red-700 transition-colors disabled:opacity-50"
                >
                  <Ban className="w-4 h-4 text-red-500" />
                  <span>Reject Filing</span>
                </button>
              </div>
            </div>
          ) : (
            <div className="bg-white border border-slate-200 rounded-xl shadow-sm p-5">
              <p className="text-sm font-semibold text-slate-900">
                Final decision recorded: {statusLabel(audit?.status)}
              </p>
              <p className="text-xs text-slate-500 mt-1">
                This filing can no longer be edited. The decision and every
                correction are preserved in the append-only audit trail.
              </p>
              {isApproved && (
                <button
                  type="button"
                  onClick={() => handleExport('pdf')}
                  disabled={!canExport || exporting !== null}
                  className="mt-3 inline-flex items-center space-x-1.5 px-4 py-2 rounded-lg text-sm font-semibold text-white bg-brand-600 hover:bg-brand-700 disabled:opacity-50"
                >
                  <FileDown className="w-4 h-4" />
                  <span>Download approved PDF</span>
                </button>
              )}
            </div>
          )}
        </div>
      )}

      {viewTab === 'logs' && (
        <div className="bg-white border border-slate-200 rounded-xl shadow-sm overflow-hidden">
          <div className="px-6 py-4 border-b border-slate-200 bg-slate-50">
            <h3 className="font-bold text-slate-900 text-sm uppercase tracking-wider">
              Immutable Append-Only Audit Trail
            </h3>
            <p className="text-xs text-slate-500">
              Permanent chronological record of automated ingestion, checkpoint triggers, and human decisions
            </p>
          </div>

          <div className="divide-y divide-slate-200">
            {logs.length === 0 && (
              <div className="p-8 text-center text-sm text-slate-500">
                No audit-trail entries have been recorded yet.
              </div>
            )}
            {logs.map((log) => (
              <div key={log.id} className="p-4 sm:p-5 hover:bg-slate-50/50 transition-colors">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                  <div className="space-y-1">
                    <div className="flex items-center space-x-2">
                      <span className="text-xs font-bold bg-slate-100 text-slate-800 px-2 py-0.5 rounded border border-slate-200">
                        {log.action}
                      </span>
                      {log.metric_name && (
                        <span className="text-xs font-semibold text-slate-700">
                          {log.metric_name}
                        </span>
                      )}
                      {log.previous_value !== null && log.new_value !== null && (
                        <span className="text-xs font-mono text-slate-500">
                          (${log.previous_value?.toLocaleString()} → ${log.new_value?.toLocaleString()})
                        </span>
                      )}
                    </div>
                    {log.comments && (
                      <p className="text-xs text-slate-600 italic">"{log.comments}"</p>
                    )}
                  </div>
                  <div className="text-right text-xs text-slate-400">
                    <div>{log.reviewer_email || 'system@agent'}</div>
                    <div>{formatLocalTimestamp(log.created_at)}</div>
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {approveConfirmOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 backdrop-blur-xs p-4">
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="approve-confirm-title"
            className="bg-white rounded-2xl max-w-md w-full shadow-xl border border-slate-200 p-6 space-y-4"
          >
            <div className="flex items-start space-x-3">
              <div className="p-2 rounded-full bg-emerald-50 text-emerald-600">
                <ShieldCheck className="w-6 h-6" />
              </div>
              <div>
                <h3 id="approve-confirm-title" className="font-bold text-slate-900">
                  Confirm approval
                </h3>
                <p className="text-sm text-slate-600 mt-1">
                  Approval is final. Only the approved values will be exported,
                  and the decision is permanently recorded in the audit trail.
                </p>
              </div>
            </div>

            {decisionError && (
              <div className="flex items-start space-x-2 rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-red-800">
                <AlertCircle className="w-4 h-4 mt-0.5 shrink-0 text-red-600" />
                <span>{decisionError}</span>
              </div>
            )}

            <div className="flex items-center justify-end space-x-3 pt-2">
              <button
                type="button"
                onClick={() => setApproveConfirmOpen(false)}
                disabled={submitting}
                className="px-4 py-2 border border-slate-300 rounded-lg text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={confirmApprove}
                disabled={submitting}
                className="inline-flex items-center space-x-1.5 px-4 py-2 bg-emerald-600 hover:bg-emerald-700 text-white text-sm font-semibold rounded-lg disabled:opacity-50"
              >
                {submitting ? (
                  <Loader2 className="w-4 h-4 animate-spin" />
                ) : (
                  <Check className="w-4 h-4" />
                )}
                <span>Confirm approval</span>
              </button>
            </div>
          </div>
        </div>
      )}

      {rejectOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 backdrop-blur-xs p-4">
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="reject-dialog-title"
            className="bg-white rounded-2xl max-w-md w-full shadow-xl border border-slate-200 p-6 space-y-4"
          >
            <div className="flex items-start space-x-3">
              <div className="p-2 rounded-full bg-red-50 text-red-600">
                <Ban className="w-6 h-6" />
              </div>
              <div>
                <h3 id="reject-dialog-title" className="font-bold text-slate-900">
                  Reject filing
                </h3>
                <p className="text-sm text-slate-600 mt-1">
                  Rejection is final. A written reason is required and is stored
                  permanently in the audit trail.
                </p>
              </div>
            </div>

            <div>
              <label
                htmlFor="reject-reason"
                className="block text-xs font-semibold text-slate-700 uppercase tracking-wider mb-1.5"
              >
                Rejection reason (required)
              </label>
              <textarea
                id="reject-reason"
                rows={3}
                value={rejectReason}
                onChange={(e) => setRejectReason(e.target.value)}
                placeholder="Describe the discrepancy or the reason the filing cannot be approved..."
                className="w-full border border-slate-300 rounded-lg px-3 py-2 text-sm text-slate-900 focus:ring-brand-500 focus:border-brand-500"
              />
            </div>

            {decisionError && (
              <div className="flex items-start space-x-2 rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-red-800">
                <AlertCircle className="w-4 h-4 mt-0.5 shrink-0 text-red-600" />
                <span>{decisionError}</span>
              </div>
            )}

            <div className="flex items-center justify-end space-x-3 pt-2">
              <button
                type="button"
                onClick={() => setRejectOpen(false)}
                disabled={submitting}
                className="px-4 py-2 border border-slate-300 rounded-lg text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={confirmReject}
                disabled={submitting || !rejectReason.trim()}
                className="inline-flex items-center space-x-1.5 px-4 py-2 bg-red-600 hover:bg-red-700 text-white text-sm font-semibold rounded-lg disabled:opacity-50"
              >
                {submitting ? (
                  <Loader2 className="w-4 h-4 animate-spin" />
                ) : (
                  <Ban className="w-4 h-4" />
                )}
                <span>Confirm rejection</span>
              </button>
            </div>
          </div>
        </div>
      )}

      <ReviewModal
        isOpen={isModalOpen}
        metric={selectedMetric}
        onClose={() => setIsModalOpen(false)}
        onSave={handleSaveMetric}
      />
    </div>
  )
}
