import { useEffect, useState, type DependencyList } from 'react'

/** Runs an asynchronous drawing function and ignores results that arrive too late. */
export function useDrawing(draw: () => string | Promise<string>, deps: DependencyList): { svg: string; error: string } {
  const [state, setState] = useState({ svg: '', error: '' })
  useEffect(() => {
    let live = true
    setState({ svg: '', error: '' })
    Promise.resolve().then(draw).then(
      svg => { if (live) setState({ svg, error: '' }) },
      (e: unknown) => { if (live) setState({ svg: '', error: e instanceof Error ? e.message : 'unknown error' }) },
    )
    return () => { live = false }
  }, deps)
  return state
}
