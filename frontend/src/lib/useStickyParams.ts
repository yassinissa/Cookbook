import { useCallback, useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'

const PREFIX = 'cookbook_list:'

/** Forget every remembered list filter — on sign-out, so the next person on a
 *  shared iPad doesn't open a list filtered to someone else's brand. */
export function clearStickyParams() {
  Object.keys(sessionStorage)
    .filter((k) => k.startsWith(PREFIX))
    .forEach((k) => sessionStorage.removeItem(k))
}

function readStored<T extends Record<string, string>>(id: string, defaults: T): Partial<T> | null {
  try {
    const raw = JSON.parse(sessionStorage.getItem(PREFIX + id) ?? 'null') as Record<string, unknown> | null
    if (!raw) return null
    const out: Record<string, string> = {}
    for (const key of Object.keys(defaults))
      if (typeof raw[key] === 'string' && raw[key] !== defaults[key]) out[key] = raw[key] as string
    return Object.keys(out).length ? (out as Partial<T>) : null
  } catch {
    return null
  }
}

/**
 * A list screen's filters, kept in the URL and remembered for the session.
 *
 * Opening the list without any filter in the address (the recipe page's Back
 * button, the sidebar, a redirect after a save) brings back the ones it was
 * left with, so "Luma" is still "Luma" after looking at one of its dishes. An
 * address that names a filter always wins, and clicking the list's own nav
 * link while already on it clears them.
 *
 * `defaults` must be a module-level constant; a value equal to its default is
 * kept out of the URL.
 */
export function useStickyParams<T extends Record<string, string>>(id: string, defaults: T) {
  const [params, setParams] = useSearchParams()
  const keys = Object.keys(defaults)
  const inUrl = keys.some((k) => params.has(k))
  const [restoring, setRestoring] = useState(() => (inUrl ? null : readStored(id, defaults)))

  const values = { ...defaults } as T
  for (const key of keys) {
    const v = inUrl ? params.get(key) : restoring?.[key]
    if (v != null) (values as Record<string, string>)[key] = v
  }

  const write = useCallback(
    (next: Record<string, string>) =>
      setParams(
        (prev) => {
          const out = new URLSearchParams(prev)
          for (const key of Object.keys(defaults)) {
            if (next[key] === defaults[key]) out.delete(key)
            else out.set(key, next[key])
          }
          return out
        },
        { replace: true, preventScrollReset: true },
      ),
    [setParams, defaults],
  )

  // put the remembered filters in the address; `restoring` covers the render(s)
  // until they get there, so the unfiltered list never flashes
  useEffect(() => {
    if (!restoring) return
    if (inUrl) setRestoring(null)
    else write({ ...defaults, ...restoring } as T)
  }, [restoring, inUrl, write, defaults])

  const serialised = JSON.stringify(values)
  useEffect(() => {
    sessionStorage.setItem(PREFIX + id, serialised)
  }, [id, serialised])

  const set = (patch: Partial<T>) => {
    setRestoring(null)
    write({ ...values, ...patch })
  }
  const activeCount = (ignore: (keyof T)[] = []) =>
    keys.filter((k) => !ignore.includes(k) && values[k] !== defaults[k]).length

  return { values, set, reset: () => set(defaults), activeCount }
}
