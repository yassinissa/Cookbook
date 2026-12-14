import { useEffect, useRef, useState } from 'react'

/**
 * A search box whose value lives in the URL. Typing is held locally and
 * written to the URL once it pauses — writing every keystroke straight to the
 * search params drops characters when keys land faster than the router
 * re-renders, and fires a request per letter.
 */
export function useSearchParamInput(value: string, commit: (v: string) => void, delay = 250) {
  const [text, setText] = useState(value)
  const committed = useRef(value)
  const commitRef = useRef(commit)
  useEffect(() => {
    commitRef.current = commit
  })

  // the URL changed from outside — "clear filters", back / forward
  useEffect(() => {
    if (value !== committed.current) {
      committed.current = value
      setText(value)
    }
  }, [value])

  useEffect(() => {
    if (text === committed.current) return
    const id = setTimeout(() => {
      committed.current = text
      commitRef.current(text)
    }, delay)
    return () => clearTimeout(id)
  }, [text, delay])

  return [text, setText] as const
}
