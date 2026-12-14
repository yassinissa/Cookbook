import { useEffect, useRef, useState } from 'react'

// how far each list had been unrolled, so going back lands on the same row
const unrolled = new Map<string, number>()

/**
 * Render a long list a screenful at a time: 600+ rows put ~27,000 elements on
 * the page, which made typing in the search box stutter on the iPads. Attach
 * `sentinel` to an element after the rows; more are added before it is reached.
 */
export function useProgressive<T>(items: T[], key: string, step = 60) {
  const [shown, setShown] = useState(() => unrolled.get(key) ?? step)
  const [currentKey, setCurrentKey] = useState(key)
  if (key !== currentKey) {
    // a different filter is a different list — start from its top
    setCurrentKey(key)
    setShown(step)
  }
  const sentinel = useRef<HTMLDivElement>(null)
  const hasMore = shown < items.length

  useEffect(() => {
    unrolled.set(key, shown)
  }, [key, shown])

  useEffect(() => {
    const el = sentinel.current
    if (!el || !hasMore) return
    // re-created after each step: an observer only reports changes, and the
    // sentinel may still be in range once the new rows are in
    const io = new IntersectionObserver(
      (entries) => entries.some((e) => e.isIntersecting) && setShown((n) => n + step),
      { rootMargin: '1200px 0px' },
    )
    io.observe(el)
    return () => io.disconnect()
  }, [hasMore, shown, step])

  return { visible: hasMore ? items.slice(0, shown) : items, sentinel, hasMore }
}
