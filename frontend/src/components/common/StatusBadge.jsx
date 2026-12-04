import React from 'react'
import { AlertTriangle, CheckCircle2, Clock } from 'lucide-react'
import { statusLabel } from '../../utils/status'

const STATUS_STYLES = {
  APPROVED: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  COMPLETED: 'bg-sky-50 text-sky-700 border-sky-200',
  PENDING_REVIEW: 'bg-amber-50 text-amber-700 border-amber-200',
  FLAGGED: 'bg-orange-50 text-orange-700 border-orange-200',
  REJECTED: 'bg-red-50 text-red-700 border-red-200',
}

const DEFAULT_STYLE = 'bg-slate-50 text-slate-600 border-slate-200'

function StatusIcon({ status }) {
  if (status === 'APPROVED' || status === 'COMPLETED') {
    return <CheckCircle2 className="w-3.5 h-3.5" />
  }
  if (status === 'PENDING_REVIEW' || status === 'FLAGGED') {
    return <Clock className="w-3.5 h-3.5" />
  }
  if (status === 'REJECTED') {
    return <AlertTriangle className="w-3.5 h-3.5" />
  }
  // Unknown statuses get no icon rather than a misleading success tick.
  return null
}

/**
 * Renders a canonical status label with consistent colours on every page.
 */
export default function StatusBadge({ status, className = '' }) {
  const key = String(status || '').trim().toUpperCase()

  return (
    <span
      className={`inline-flex items-center space-x-1 text-xs px-2.5 py-1 rounded-full font-semibold border ${
        STATUS_STYLES[key] || DEFAULT_STYLE
      } ${className}`}
    >
      <StatusIcon status={key} />
      <span>{statusLabel(status)}</span>
    </span>
  )
}
