import { MoreHorizontal } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { NavLink, Outlet, useLocation } from 'react-router-dom'

import { BrandMark } from '../components/brand-mark'
import {
  DESKTOP_NAVIGATION,
  MOBILE_MORE_NAVIGATION,
  MOBILE_PRIMARY_NAVIGATION,
  type NavigationItem,
} from '../components/navigation/navigation'
import { Dialog } from '../components/ui/dialog'
import { Button } from '../components/ui/button'
import { AccountMenu } from '../features/auth/account-menu'
import { useAuth } from '../features/auth/auth-context'
import { DemoBanner } from '../features/demo/demo-banner'
import { WorkspaceSelector } from '../features/workspaces/workspace-selector'
import { cn } from '../lib/cn'
import { WorkspaceBoundary } from './workspace-boundary'
import { DemoWorkspaceProvider, WorkspaceProvider } from './workspace-provider'

function navLinkClasses({ isActive }: { isActive: boolean }): string {
  return cn(
    'flex items-center gap-2.5 rounded-md px-3 py-2 text-sm font-medium transition-colors',
    'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#2E7D32]',
    isActive
      ? 'bg-emerald-50 text-[#2E7D32]'
      : 'text-neutral-600 hover:bg-neutral-100 hover:text-[#333333]',
  )
}

export function DesktopSidebar() {
  return (
    <aside className="hidden min-h-screen w-60 shrink-0 flex-col border-r border-neutral-200 bg-white lg:flex">
      <div className="border-b border-neutral-100 px-5 py-5">
        <BrandMark />
      </div>
      <div className="border-b border-neutral-100 px-3 py-3">
        <WorkspaceSelector />
      </div>
      <nav aria-label="Primary" className="flex-1 space-y-1 overflow-y-auto px-3 py-4">
        {DESKTOP_NAVIGATION.map((item) => (
          <SidebarLink key={item.to} item={item} />
        ))}
      </nav>
      <div className="border-t border-neutral-100 p-3">
        <AccountMenu />
      </div>
    </aside>
  )
}

function SidebarLink({ item }: { item: NavigationItem }) {
  const Icon = item.icon
  return (
    <NavLink to={item.to} className={navLinkClasses}>
      <Icon aria-hidden="true" className="size-4" />
      {item.label}
    </NavLink>
  )
}

function MobileHeader() {
  return (
    <header className="sticky top-0 z-30 border-b border-neutral-200 bg-white px-3 py-2.5 lg:hidden">
      <div className="flex items-center justify-between gap-3">
        <BrandMark compact />
        <div className="min-w-0 flex-1">
          <WorkspaceSelector compact />
        </div>
      </div>
    </header>
  )
}

export function MobileBottomNavigation() {
  const [moreOpen, setMoreOpen] = useState(false)
  const location = useLocation()
  const auth = useAuth()
  const moreActive = MOBILE_MORE_NAVIGATION.some((item) => location.pathname === item.to)

  return (
    <>
      <nav
        aria-label="Primary mobile"
        className="fixed inset-x-0 bottom-0 z-40 border-t border-neutral-200 bg-white pb-[env(safe-area-inset-bottom)] lg:hidden"
      >
        <div className="grid grid-cols-4">
          {MOBILE_PRIMARY_NAVIGATION.map((item) => (
            <MobileNavLink key={item.to} item={item} />
          ))}
          <button
            type="button"
            onClick={() => setMoreOpen(true)}
            aria-haspopup="dialog"
            className={cn(
              'flex min-h-14 flex-col items-center justify-center gap-0.5 px-1 text-[11px] font-medium',
              moreActive ? 'text-[#2E7D32]' : 'text-neutral-600',
              'focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-[#2E7D32]',
            )}
          >
            <MoreHorizontal aria-hidden="true" className="size-5" />
            More
          </button>
        </div>
      </nav>
      <Dialog
        open={moreOpen}
        onClose={() => setMoreOpen(false)}
        title="More"
        description="Fee ledger, reminders, reports, settings and account."
      >
        <nav aria-label="More destinations" className="space-y-1">
          {MOBILE_MORE_NAVIGATION.map((item) => (
            <MobileNavLink key={item.to} item={item} onNavigate={() => setMoreOpen(false)} large />
          ))}
        </nav>
        <div className="mt-4 border-t border-neutral-200 pt-4">
          {auth.mode === 'demo' ? (
            <>
              <p className="truncate text-sm font-medium text-[#333333]">Synthetic demo session</p>
              <Button
                variant="secondary"
                className="mt-2 w-full"
                onClick={() => {
                  setMoreOpen(false)
                  void auth.exitDemo()
                }}
              >
                Exit demo
              </Button>
            </>
          ) : (
            <>
              <p className="truncate text-sm font-medium text-[#333333]">
                {auth.user?.email ?? 'Signed-in user'}
              </p>
              <Button
                variant="secondary"
                className="mt-2 w-full"
                onClick={() => {
                  setMoreOpen(false)
                  void auth.signOut()
                }}
              >
                Sign out
              </Button>
            </>
          )}
        </div>
      </Dialog>
    </>
  )
}

function MobileNavLink({
  item,
  onNavigate,
  large = false,
}: {
  item: NavigationItem
  onNavigate?: () => void
  large?: boolean
}) {
  const Icon = item.icon
  return (
    <NavLink
      to={item.to}
      onClick={onNavigate}
      className={({ isActive }) =>
        cn(
          'flex items-center gap-3 rounded-md px-3 py-2.5 text-sm font-medium',
          'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#2E7D32]',
          large ? 'min-h-11' : 'min-h-14 flex-col justify-center gap-0.5 px-1 text-[11px]',
          isActive
            ? 'bg-emerald-50 text-[#2E7D32]'
            : 'text-neutral-600 hover:bg-neutral-100 hover:text-[#333333]',
        )
      }
    >
      <Icon aria-hidden="true" className={large ? 'size-4' : 'size-5'} />
      {item.label}
    </NavLink>
  )
}

export function AppShell() {
  const auth = useAuth()
  if (auth.mode === 'demo') {
    return (
      <DemoWorkspaceProvider>
        <ShellFrame demo>
          <Outlet />
        </ShellFrame>
      </DemoWorkspaceProvider>
    )
  }
  return (
    <WorkspaceProvider>
      <ShellFrame>
        <WorkspaceBoundary>
          <Outlet />
        </WorkspaceBoundary>
      </ShellFrame>
    </WorkspaceProvider>
  )
}

function ShellFrame({ demo = false, children }: { demo?: boolean; children: ReactNode }) {
  return (
    <>
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:absolute focus:top-2 focus:left-2 focus:z-50 focus:rounded focus:bg-white focus:px-3 focus:py-2 focus:text-sm focus:shadow"
      >
        Skip to main content
      </a>
      <div className="min-h-screen bg-[#FAFAF5] text-[#333333] lg:flex">
        <DesktopSidebar />
        <div className="flex min-w-0 flex-1 flex-col">
          <MobileHeader />
          {demo ? <DemoBanner /> : null}
          <main
            id="main-content"
            className="mx-auto w-full max-w-[1180px] flex-1 px-4 pt-5 pb-28 sm:px-6 lg:px-8 lg:py-8"
          >
            {children}
          </main>
          <MobileBottomNavigation />
        </div>
      </div>
    </>
  )
}
