import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'

import { App } from './App'
import './styles/base.css'

// A tab left open across a release asks for a screen file that no longer exists.
// Reload once to get the new build; a second failure shows the error screen.
window.addEventListener('vite:preloadError', () => {
  const last = Number(sessionStorage.getItem('cookbook_chunk_reload') ?? 0)
  if (!navigator.onLine || Date.now() - last < 60_000) return
  sessionStorage.setItem('cookbook_chunk_reload', String(Date.now()))
  window.location.reload()
})

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
