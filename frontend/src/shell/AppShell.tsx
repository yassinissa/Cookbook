import { Suspense } from 'react'
import { Outlet, ScrollRestoration, useLocation } from 'react-router-dom'

import { BottomNav } from './BottomNav'
import { Sidebar } from './Sidebar'
import { TopBar } from './TopBar'
import { LoadingRow } from '@/components/States'
import { useI18n } from '@/i18n'

// Lists go back to where they were left however they are reopened (browser
// back, the page's own Back button, the sidebar); any other page opens at its top.
const REMEMBER_SCROLL = new Set(['/recipes/dishes', '/recipes/production', '/standards', '/kitchen'])

export function AppShell() {
  const { t } = useI18n()
  // A kitchen guide is read off an iPad stood up at the station — give the
  // recipe the whole screen. The page's own back button returns to /kitchen,
  // where the navigation comes back.
  const { pathname } = useLocation()
  const standMode = /^\/kitchen\/(dishes|production)\//.test(pathname)
  return (
    <div className="flex min-h-screen bg-canvas">
      <a href="#main-content" className="skip-link no-print">
        {t('a11y.skipToContent')}
      </a>
      {!standMode && <Sidebar />}
      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar />
        <main id="main-content" className={standMode ? 'flex-1' : 'flex-1 pb-16 lg:pb-0'}>
          <Suspense fallback={<LoadingRow />}>
            <Outlet />
          </Suspense>
        </main>
      </div>
      {!standMode && <BottomNav />}
      <ScrollRestoration getKey={(l) => (REMEMBER_SCROLL.has(l.pathname) ? l.pathname : l.key)} />
    </div>
  )
}
