import { Navigate, type RouteObject } from 'react-router-dom'

import { FeeLedgerPage } from '../features/fee-ledger/fee-ledger-page'
import { OverviewPage } from '../features/overview/overview-page'
import { ReconciliationPage } from '../features/reconciliation/reconciliation-page'
import { RemindersPage } from '../features/reminders/reminders-page'
import { ReportsPage } from '../features/reports/reports-page'
import { SettingsPage } from '../features/settings/settings-page'
import { SignInPage } from '../features/auth/sign-in-page'
import { StudentsPage } from '../features/students/students-page'
import { AppShell } from './app-shell'
import { NotFoundPage } from './not-found-page'
import { ProtectedRoute } from './protected-route'

export const appRoutes: RouteObject[] = [
  { path: '/sign-in', element: <SignInPage /> },
  {
    element: <ProtectedRoute />,
    children: [
      { path: '/', element: <Navigate to="/overview" replace /> },
      {
        element: <AppShell />,
        children: [
          { path: '/overview', element: <OverviewPage /> },
          { path: '/students', element: <StudentsPage /> },
          { path: '/fee-ledger', element: <FeeLedgerPage /> },
          { path: '/reconciliation', element: <ReconciliationPage /> },
          { path: '/reminders', element: <RemindersPage /> },
          { path: '/reports', element: <ReportsPage /> },
          { path: '/settings', element: <SettingsPage /> },
        ],
      },
    ],
  },
  { path: '*', element: <NotFoundPage /> },
]
