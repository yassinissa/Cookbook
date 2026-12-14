const PREFIX = 'cookbook_list:'

/** Forget every remembered list filter — on sign-out, so the next person on a
 *  shared iPad doesn't open a list filtered to someone else's brand. */
export function clearStickyParams() {
  Object.keys(sessionStorage)
    .filter((k) => k.startsWith(PREFIX))
    .forEach((k) => sessionStorage.removeItem(k))
}

/** The remembered values that differ from the defaults, or null. */
export function readStored<T extends Record<string, string>>(id: string, defaults: T): Partial<T> | null {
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

export function store(id: string, serialised: string) {
  sessionStorage.setItem(PREFIX + id, serialised)
}
