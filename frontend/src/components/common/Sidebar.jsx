import React from 'react'
import { NavLink } from 'react-router-dom'
import { LayoutDashboard, FileSearch, CheckSquare, History } from 'lucide-react'

const LINKS = [
  { to: '/dashboard', label: 'Dashboard', icon: LayoutDashboard },
  { to: '/audit/new', label: 'New Filing Audit', icon: FileSearch },
  { to: '/audit/review', label: 'Human Review', icon: CheckSquare },
  { to: '/history', label: 'Audit History', icon: History },
]

const desktopLinkClass = ({ isActive }) =>
  `flex items-center space-x-3 px-3 py-2.5 rounded-lg text-sm font-medium transition-colors ${
    isActive
      ? 'bg-brand-600 text-white shadow-sm'
      : 'text-slate-400 hover:text-white hover:bg-slate-800'
  }`

const mobileLinkClass = ({ isActive }) =>
  `flex items-center space-x-1.5 px-3 py-2 rounded-lg text-xs font-medium whitespace-nowrap transition-colors ${
    isActive
      ? 'bg-brand-600 text-white shadow-sm'
      : 'text-slate-400 hover:text-white hover:bg-slate-800'
  }`

export default function Sidebar() {
  return (
    <>
      {/* Mobile: horizontal workspace navigation */}
      <nav
        aria-label="Auditor workspace"
        className="md:hidden w-full bg-slate-900 px-2 py-2 overflow-x-auto"
      >
        <div className="flex items-center space-x-1 min-w-max">
          {LINKS.map((link) => {
            const Icon = link.icon
            return (
              <NavLink key={link.to} to={link.to} className={mobileLinkClass}>
                <Icon className="w-4 h-4" />
                <span>{link.label}</span>
              </NavLink>
            )
          })}
        </div>
      </nav>

      {/* Desktop: vertical workspace navigation */}
      <aside className="hidden md:flex w-64 shrink-0 bg-slate-900 text-slate-300 min-h-[calc(100vh-4rem)] p-4 flex-col justify-between">
        <div className="space-y-1">
          <div className="px-3 py-2 text-xs font-semibold text-slate-500 uppercase tracking-wider">
            Auditor Workspace
          </div>
          {LINKS.map((link) => {
            const Icon = link.icon
            return (
              <NavLink
                key={link.to}
                to={link.to}
                className={desktopLinkClass}
              >
                <Icon className="w-5 h-5" />
                <span>{link.label}</span>
              </NavLink>
            )
          })}
        </div>

        <div className="pt-4 border-t border-slate-800 text-xs text-slate-500 px-3">
          <p className="font-semibold text-slate-400">Agentic Filing Auditor</p>
          <p>HITL Review Workspace</p>
        </div>
      </aside>
    </>
  )
}
