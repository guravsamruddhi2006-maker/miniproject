import React, { useState, useEffect } from 'react'
import { X, Check, AlertCircle, Loader2 } from 'lucide-react'

const formatValue = (value, unit) => {
  if (value === null || value === undefined || Number.isNaN(Number(value))) {
    return 'N/A'
  }
  const numeric = Number(value)
  const isPerShare = typeof unit === 'string' && unit.includes('/share')
  if (isPerShare) return `$${numeric.toFixed(2)}`
  return `${numeric.toLocaleString()} ${unit || ''}`.trim()
}

export default function ReviewModal({ isOpen, metric, onClose, onSave }) {
  const [value, setValue] = useState('')
  const [notes, setNotes] = useState('')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    if (metric) {
      setValue(metric.value.toString())
      setNotes('')
      setError('')
      setSaving(false)
    }
  }, [metric])

  if (!isOpen || !metric) return null

  const handleSave = async (e) => {
    e.preventDefault()
    setError('')
    const parsed = Number.parseFloat(value)
    if (Number.isNaN(parsed) || !Number.isFinite(parsed)) {
      setError('Enter a finite numeric value.')
      return
    }
    if (!notes.trim()) {
      setError('A reason is required so the correction is auditable.')
      return
    }

    setSaving(true)
    try {
      await onSave({
        ...metric,
        value: parsed,
        validation_notes: notes.trim(),
        status: 'MANUALLY_EDITED',
      })
      onClose()
    } catch (err) {
      setError(err?.message || 'The correction could not be saved.')
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 backdrop-blur-xs p-4">
      <div className="bg-white rounded-2xl max-w-lg w-full shadow-xl border border-slate-200 overflow-hidden">
        <div className="px-6 py-4 border-b border-slate-200 flex items-center justify-between bg-slate-50">
          <div>
            <h3 className="font-bold text-slate-900 text-base">Correct Financial Metric</h3>
            <p className="text-xs text-slate-500">
              Saved immediately to the append-only audit trail
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={saving}
            className="text-slate-400 hover:text-slate-600 p-1.5 rounded-lg hover:bg-slate-100"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <form onSubmit={handleSave} className="p-6 space-y-4">
          <div>
            <label className="block text-xs font-semibold text-slate-700 uppercase tracking-wider mb-1">
              Metric Name
            </label>
            <input
              type="text"
              value={metric.name}
              disabled
              className="w-full bg-slate-100 border border-slate-300 rounded-lg px-3 py-2 text-sm text-slate-600 font-medium"
            />
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <span className="block text-xs font-semibold text-slate-500 uppercase tracking-wider mb-1">
                Original extracted value
              </span>
              <p className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-sm font-mono text-slate-700">
                {formatValue(metric.original_value ?? metric.value, metric.unit)}
              </p>
            </div>
            <div>
              <label
                htmlFor="metric-corrected-value"
                className="block text-xs font-semibold text-slate-700 uppercase tracking-wider mb-1"
              >
                Corrected value ({metric.unit})
              </label>
              <input
                id="metric-corrected-value"
                type="number"
                step="any"
                value={value}
                onChange={(e) => setValue(e.target.value)}
                className="w-full border border-slate-300 rounded-lg px-3 py-2 text-sm font-mono font-bold text-slate-900 focus:ring-brand-500 focus:border-brand-500"
              />
            </div>
          </div>

          {metric.source_snippet && (
            <div className="p-3 bg-slate-50 border border-slate-200 rounded-lg text-xs text-slate-600">
              <span className="font-semibold block text-slate-700 mb-1">Filing Evidence Snippet:</span>
              <p className="italic font-serif">"{metric.source_snippet}"</p>
            </div>
          )}

          <div>
            <label
              htmlFor="metric-correction-reason"
              className="block text-xs font-semibold text-slate-700 uppercase tracking-wider mb-1"
            >
              Reason for correction (required)
            </label>
            <textarea
              id="metric-correction-reason"
              rows={3}
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              placeholder="e.g. Corrected against the Consolidated Statement of Operations, footnote 12."
              className="w-full border border-slate-300 rounded-lg px-3 py-2 text-sm text-slate-900 focus:ring-brand-500 focus:border-brand-500"
            />
          </div>

          {error && (
            <div className="flex items-start space-x-2 rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-red-800">
              <AlertCircle className="w-4 h-4 mt-0.5 shrink-0 text-red-600" />
              <span>{error}</span>
            </div>
          )}

          <div className="flex items-center justify-end space-x-3 pt-3 border-t border-slate-100">
            <button
              type="button"
              onClick={onClose}
              disabled={saving}
              className="px-4 py-2 border border-slate-300 rounded-lg text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving}
              className="inline-flex items-center space-x-1.5 px-4 py-2 bg-brand-600 hover:bg-brand-700 text-white text-sm font-semibold rounded-lg shadow-xs disabled:opacity-50"
            >
              {saving ? (
                <Loader2 className="w-4 h-4 animate-spin" />
              ) : (
                <Check className="w-4 h-4" />
              )}
              <span>{saving ? 'Saving...' : 'Save Correction'}</span>
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}
