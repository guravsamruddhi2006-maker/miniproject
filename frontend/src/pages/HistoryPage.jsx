import React, { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  CheckCircle2,
  Clock,
  Eye,
  AlertTriangle,
  Loader2,
  ArrowRight,
  RefreshCw,
} from 'lucide-react'
import { api } from '../services/api'

export default function HistoryPage() {
  const [history, setHistory] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const loadHistory = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const data = await api.audit.history()
      setHistory(Array.isArray(data) ? data : [])
    } catch (err) {
      setError(err.message || 'Failed to load audit history.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadHistory()
  }, [loadHistory])

  const getStatusBadge = (status) => {
    switch (status) {
      case 'APPROVED':
      case 'COMPLETED':
        return (
          <span className="inline-flex items-center space-x-1 bg-emerald-50 text-emerald-700 text-xs px-2.5 py-1 rounded-full font-semibold border border-emerald-200">
            <CheckCircle2 className="w-3.5 h-3.5" />
            <span>Approved</span>
          </span>
        )
      case 'PENDING_REVIEW':
        return (
          <span className="inline-flex items-center space-x-1 bg-amber-50 text-amber-700 text-xs px-2.5 py-1 rounded-full font-semibold border border-amber-200">
            <Clock className="w-3.5 h-3.5" />
            <span>Pending Review</span>
          </span>
        )
      case 'REJECTED':
        return (
          <span className="inline-flex items-center space-x-1 bg-red-50 text-red-700 text-xs px-2.5 py-1 rounded-full font-semibold border border-red-200">
            <AlertTriangle className="w-3.5 h-3.5" />
            <span>Rejected</span>
          </span>
        )
      default:
        return (
          <span className="text-xs font-semibold text-slate-600">{status}</span>
        )
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">
            Audit History & Trail
          </h1>
          <p className="text-sm text-slate-500">
            Permanent record of audited financial filings and human decisions
          </p>
        </div>
        <Link
          to="/audit/new"
          className="inline-flex items-center justify-center space-x-2 bg-brand-600 hover:bg-brand-700 text-white font-medium px-4 py-2 rounded-lg transition-colors text-sm shadow-sm shrink-0"
        >
          <span>New Audit</span>
          <ArrowRight className="w-4 h-4" />
        </Link>
      </div>

      {loading ? (
        <div className="py-20 flex flex-col items-center justify-center space-y-3">
          <Loader2 className="w-8 h-8 text-brand-600 animate-spin" />
          <p className="text-sm text-slate-500 font-medium">
            Fetching historical audit records...
          </p>
        </div>
      ) : error ? (
        <div className="p-4 bg-red-50 border border-red-200 rounded-xl flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 text-red-800">
          <div className="flex items-start space-x-2 text-sm">
            <AlertTriangle className="w-4 h-4 text-red-500 mt-0.5 shrink-0" />
            <span>{error}</span>
          </div>
          <button
            type="button"
            onClick={loadHistory}
            className="inline-flex items-center justify-center space-x-1.5 px-3 py-1.5 rounded-lg border border-red-300 bg-white text-xs font-semibold text-red-700 hover:bg-red-100"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            <span>Retry</span>
          </button>
        </div>
      ) : history.length === 0 ? (
        <div className="bg-white border border-slate-200 rounded-xl p-12 text-center space-y-3">
          <p className="text-slate-600 font-medium">
            No financial filings have been audited yet.
          </p>
          <Link
            to="/audit/new"
            className="inline-block px-4 py-2 bg-brand-600 text-white text-sm font-semibold rounded-lg"
          >
            Run Your First Audit
          </Link>
        </div>
      ) : (
        <div className="bg-white border border-slate-200 rounded-xl shadow-sm overflow-hidden">
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-200 text-sm">
              <thead className="bg-slate-50 text-slate-500 font-semibold text-xs uppercase tracking-wider text-left">
                <tr>
                  <th className="px-6 py-3.5 whitespace-nowrap">
                    Filing / Ticker
                  </th>
                  <th className="px-6 py-3.5 whitespace-nowrap">Fiscal Year</th>
                  <th className="px-6 py-3.5 whitespace-nowrap">Audit Status</th>
                  <th className="px-6 py-3.5 whitespace-nowrap">AI Confidence</th>
                  <th className="px-6 py-3.5 whitespace-nowrap">
                    Metrics Extracted
                  </th>
                  <th className="px-6 py-3.5 text-right whitespace-nowrap">
                    Actions
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200 bg-white">
                {history.map((item) => (
                  <tr
                    key={item.id}
                    className="hover:bg-slate-50 transition-colors"
                  >
                    <td className="px-6 py-4">
                      <div className="font-bold text-slate-900 whitespace-nowrap">
                        {item.ticker} ({item.filing_type})
                      </div>
                      <div className="text-xs text-slate-400">
                        Audit #{item.id}
                      </div>
                    </td>
                    <td className="px-6 py-4 font-medium text-slate-700">
                      {item.year}
                    </td>
                    <td className="px-6 py-4">{getStatusBadge(item.status)}</td>
                    <td className="px-6 py-4 font-mono font-medium text-slate-700">
                      {Math.round((item.confidence_overall || 0) * 100)}%
                    </td>
                    <td className="px-6 py-4 text-xs text-slate-600">
                      {item.metrics?.length ?? 0} metrics
                    </td>
                    <td className="px-6 py-4 text-right">
                      <Link
                        to={`/audit/review?id=${item.id}`}
                        className="inline-flex items-center space-x-1 text-xs font-semibold text-brand-600 hover:text-brand-800 bg-brand-50 hover:bg-brand-100 px-3 py-1.5 rounded-lg transition-colors border border-brand-200 whitespace-nowrap"
                      >
                        <Eye className="w-3.5 h-3.5" />
                        <span>Inspect</span>
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  )
}
