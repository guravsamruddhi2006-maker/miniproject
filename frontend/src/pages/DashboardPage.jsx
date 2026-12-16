import React, { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  FileCheck,
  AlertTriangle,
  TrendingUp,
  Award,
  ArrowRight,
  Eye,
  Sparkles,
  FileText,
  Loader2,
  AlertCircle,
  RefreshCw,
  XCircle,
} from 'lucide-react'
import { api } from '../services/api'
import { useAuth } from '../context/AuthContext'
import { summarizeAudits } from '../utils/dashboard'
import { statusLabel } from '../utils/status'

export default function DashboardPage() {
  const { user } = useAuth()
  const [history, setHistory] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const loadData = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const data = await api.audit.history()
      setHistory(Array.isArray(data) ? data : [])
    } catch (err) {
      setError(err.message || 'Failed to load dashboard data.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadData()
  }, [loadData])

  const { totalAudits, pendingCount, approvedCount, rejectedCount, avgXbrl } =
    summarizeAudits(history)

  const stats = [
    {
      label: 'Total Filings Audited',
      value: totalAudits.toString(),
      icon: FileCheck,
      color: 'text-blue-600 bg-blue-50',
    },
    {
      label: 'Pending Human Review',
      hint: 'Awaiting auditor action',
      value: pendingCount.toString(),
      icon: AlertTriangle,
      color: 'text-amber-600 bg-amber-50',
    },
    {
      label: 'Approved & Finalized',
      value: approvedCount.toString(),
      icon: TrendingUp,
      color: 'text-emerald-600 bg-emerald-50',
    },
    {
      label: 'Rejected & Finalized',
      value: rejectedCount.toString(),
      icon: XCircle,
      color: 'text-red-600 bg-red-50',
    },
    {
      label: 'Avg SEC XBRL Accuracy',
      value: avgXbrl === null ? '—' : `${avgXbrl.toFixed(1)}%`,
      icon: Award,
      color: 'text-purple-600 bg-purple-50',
    },
  ]

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">
            Welcome back, {user?.full_name || 'Auditor'}
          </h1>
          <p className="text-sm text-slate-500">
            Human-in-the-Loop Financial Filing Verification Console • SEC EDGAR & XBRL Ground Truth Engine
          </p>
        </div>
        <div className="flex items-center space-x-3">
          <Link
            to="/audit/new"
            className="inline-flex items-center space-x-2 bg-brand-600 hover:bg-brand-700 text-white font-semibold px-4 py-2.5 rounded-lg transition-colors text-sm shadow-sm"
          >
            <Sparkles className="w-4 h-4" />
            <span>New Filing Audit</span>
            <ArrowRight className="w-4 h-4" />
          </Link>
        </div>
      </div>

      {error && (
        <div className="p-4 bg-red-50 border border-red-200 rounded-xl flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 text-red-800">
          <div className="flex items-start space-x-2 text-sm">
            <AlertCircle className="w-4 h-4 text-red-500 mt-0.5 shrink-0" />
            <span>{error}</span>
          </div>
          <button
            type="button"
            onClick={loadData}
            className="inline-flex items-center justify-center space-x-1.5 px-3 py-1.5 rounded-lg border border-red-300 bg-white text-xs font-semibold text-red-700 hover:bg-red-100"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            <span>Retry</span>
          </button>
        </div>
      )}

      {loading ? (
        <div className="py-20 flex flex-col items-center justify-center space-y-3">
          <Loader2 className="w-8 h-8 text-brand-600 animate-spin" />
          <p className="text-sm text-slate-500 font-medium">
            Loading dashboard metrics...
          </p>
        </div>
      ) : (
        <>
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-5 gap-4">
            {stats.map((stat) => {
              const Icon = stat.icon
              return (
                <div
                  key={stat.label}
                  className="bg-white border border-slate-200 rounded-xl p-5 shadow-sm flex items-center space-x-4"
                >
                  <div className={`p-3 rounded-xl ${stat.color}`}>
                    <Icon className="w-6 h-6" />
                  </div>
                  <div>
                    <div className="text-2xl font-bold text-slate-900">
                      {stat.value}
                    </div>
                    <div className="text-xs font-medium text-slate-500">
                      {stat.label}
                    </div>
                    {stat.hint && (
                      <div className="text-[11px] text-amber-700 font-medium">
                        {stat.hint}
                      </div>
                    )}
                  </div>
                </div>
              )
            })}
          </div>

          <div className="bg-white border border-slate-200 rounded-xl p-6 shadow-sm space-y-4">
            <div className="flex items-center justify-between">
              <div>
                <h2 className="text-lg font-bold text-slate-900">
                  Recent Corporate Audits
                </h2>
                <p className="text-xs text-slate-500">
                  Live filing reviews and SEC EDGAR ground-truth reconciliations
                </p>
              </div>
              <Link
                to="/history"
                className="text-xs font-semibold text-brand-600 hover:text-brand-700"
              >
                View All ({totalAudits})
              </Link>
            </div>

            {history.length === 0 ? (
              <div className="py-8 text-center text-sm text-slate-500">
                No audits recorded yet. Click "New Filing Audit" to evaluate a
                company filing or upload a PDF.
              </div>
            ) : (
              <div className="divide-y divide-slate-100">
                {history.slice(0, 5).map((item) => {
                  const identity = item.document_identity
                  const secComparisonAllowed = identity
                    ? identity.comparison_allowed !== false
                    : true
                  return (
                  <div
                    key={item.id}
                    className="py-3.5 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3"
                  >
                    <div className="space-y-0.5">
                      <div className="flex items-center space-x-2 flex-wrap gap-y-1">
                        <span className="font-bold text-slate-900 text-sm">
                          {identity?.company_name || item.ticker} (
                          {identity?.reporting_year ?? item.year} {item.filing_type})
                        </span>
                        {item.document_filename && (
                          <span className="text-[11px] bg-slate-100 text-slate-600 px-2 py-0.5 rounded flex items-center space-x-1">
                            <FileText className="w-3 h-3 text-slate-400" />
                            <span>PDF Report</span>
                          </span>
                        )}
                      </div>
                      <div className="text-xs text-slate-400 flex items-center space-x-2 flex-wrap gap-y-1">
                        <span
                          title="Rule-based document extraction confidence, not financial correctness."
                        >
                          Extraction confidence:{' '}
                          {Math.round((item.confidence_overall || 0) * 100)}%
                        </span>
                        <span>•</span>
                        <span
                          className={
                            secComparisonAllowed
                              ? 'text-emerald-700 font-medium'
                              : 'text-slate-500 font-medium'
                          }
                        >
                          SEC:{' '}
                          {!secComparisonAllowed
                            ? 'not comparable'
                            : typeof item.xbrl_accuracy === 'number'
                              ? `${item.xbrl_accuracy}%`
                              : 'not available'}
                        </span>
                        <span>•</span>
                        <span>Status: {statusLabel(item.status)}</span>
                      </div>
                    </div>
                    <Link
                      to={`/audit/review?id=${item.id}`}
                      className="inline-flex items-center justify-center space-x-1 text-xs font-medium text-brand-600 hover:text-brand-800 bg-brand-50 px-2.5 py-1.5 rounded-lg border border-brand-200 shrink-0"
                    >
                      <Eye className="w-3.5 h-3.5" />
                      <span>Inspect</span>
                    </Link>
                  </div>
                  )
                })}
              </div>
            )}
          </div>
        </>
      )}
    </div>
  )
}
