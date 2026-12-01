import { useEffect, useMemo, useState } from 'react'
import { api } from '../api/client.ts'
import { requestBody, type CostReport, type CostSettings } from './model.ts'

/** Keeps an estimate in step with the diagram, and with prices while they are being collected. */
export function useCost(nodes: Parameters<typeof requestBody>[0] | null, settings: CostSettings) {
  const body = useMemo(() => (nodes?.length ? JSON.stringify(requestBody(nodes, settings)) : ''), [nodes, settings])
  const [report, setReport] = useState<CostReport | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const [tick, setTick] = useState(0)
  useEffect(() => {
    if (!body) { setReport(null); setError(''); setLoading(false); return }
    let live = true
    let timer = 0
    let delay = 400
    const load = () => {
      setLoading(true)
      api.estimateCost(body).then(r => {
        if (!live) return
        setReport(r); setError('')
        // Prices arrive source by source during a first sync.
        if (r.prices.syncing) { delay = 6000; timer = window.setTimeout(load, delay) }
      }, () => {
        if (live) setError('The cost could not be calculated. Check that the server is running.')
      }).finally(() => { if (live) setLoading(false) })
    }
    timer = window.setTimeout(load, delay)
    return () => { live = false; window.clearTimeout(timer) }
  }, [body, tick])
  return { report, error, loading, retry: () => setTick(t => t + 1) }
}
