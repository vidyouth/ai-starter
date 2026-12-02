import { FileText, FlaskConical, History, LayoutDashboard, type LucideIcon } from 'lucide-react'

export interface NavItem {
  to: string
  label: string
  title: string
  icon: LucideIcon
  end?: boolean
}

export const NAV_ITEMS: NavItem[] = [
  { to: '/', label: 'Dashboard', title: 'Overview', icon: LayoutDashboard, end: true },
  { to: '/documents', label: 'Documents', title: 'Documents', icon: FileText },
  { to: '/evals', label: 'Evals', title: 'Evals', icon: FlaskConical },
  { to: '/runs', label: 'Run history', title: 'Run history', icon: History },
]
