import {
  ArrowLeftRight,
  BarChart3,
  Bell,
  LayoutDashboard,
  ReceiptText,
  Settings,
  Users,
  type LucideIcon,
} from 'lucide-react'

export interface NavigationItem {
  label: string
  to: string
  icon: LucideIcon
}

export const DESKTOP_NAVIGATION: NavigationItem[] = [
  { label: 'Overview', to: '/overview', icon: LayoutDashboard },
  { label: 'Students', to: '/students', icon: Users },
  { label: 'Fee Ledger', to: '/fee-ledger', icon: ReceiptText },
  { label: 'Reconciliation', to: '/reconciliation', icon: ArrowLeftRight },
  { label: 'Reminders', to: '/reminders', icon: Bell },
  { label: 'Reports', to: '/reports', icon: BarChart3 },
  { label: 'Settings', to: '/settings', icon: Settings },
]

export const MOBILE_PRIMARY_NAVIGATION: NavigationItem[] = [
  { label: 'Overview', to: '/overview', icon: LayoutDashboard },
  { label: 'Students', to: '/students', icon: Users },
  { label: 'Reconcile', to: '/reconciliation', icon: ArrowLeftRight },
]

export const MOBILE_MORE_NAVIGATION: NavigationItem[] = [
  { label: 'Fee Ledger', to: '/fee-ledger', icon: ReceiptText },
  { label: 'Reminders', to: '/reminders', icon: Bell },
  { label: 'Reports', to: '/reports', icon: BarChart3 },
  { label: 'Settings', to: '/settings', icon: Settings },
]
