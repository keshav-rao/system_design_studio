// Describes what travels along each connection, and how it must behave.
import { edgeId } from '../diagram/layout.ts'
import { edgeText, flowOf, isAsync, nodeName, shapeOf, type DiagramEdge, type DiagramNode } from '../diagram/model.ts'
import type { SchemaModel } from './schemaModel.ts'

export interface Contract {
  id: string; number: number; from: string; to: string; purpose: string; protocol: string; flow: string
  style: string; guarantees: [string, string][]; payload: { title: string; rows: [string, string][] }[]
}

const protocolName = (e: DiagramEdge) => e.protocol || 'Not specified'

export function contractsFor(nodes: DiagramNode[], edges: DiagramEdge[], schema: SchemaModel): Contract[] {
  const byId = new Map(nodes.map(n => [n.id, n]))
  return edges.flatMap((e, i) => {
    const s = byId.get(e.source_id)
    const t = byId.get(e.target_id)
    if (!s || !t) return []
    const flow = flowOf(e, s, t)
    const async = isAsync(e, s, t)
    const kinds = [shapeOf(s), shapeOf(t)]
    const payload: Contract['payload'] = []
    const guarantees: Contract['guarantees'] = []

    if (kinds.includes('band')) {
      guarantees.push(['Signals', 'Metrics, logs and traces'], ['Delivery', 'Best effort; must never block the request path'], ['Correlation', 'trace_id on every signal'])
    } else if (flow === 'event') {
      const deadLetter = /dead.?letter|dlq/i.test(`${t.id} ${t.label}`)
      const events = schema.events.filter(x => deadLetter ? x.broker === s.id : x.producers.includes(s.id) && x.broker === t.id || x.consumers.includes(t.id) && x.broker === s.id)
      for (const ev of events.slice(0, 4)) payload.push({ title: `${ev.name}  (${ev.topic})`, rows: ev.fields.map(f => [f.name, f.native]) })
      if (events.length > 4) payload.push({ title: `and ${events.length - 4} more events`, rows: events.slice(4).map(x => [x.name, x.topic]) })
      guarantees.push(['Delivery', 'At least once'], ['Ordering', 'Per partition key'], ['Deduplication', 'Consumer stores event_id'],
        ['Failure', deadLetter ? 'Held for inspection and replay' : 'Bounded retries, then dead letter'])
    } else if (flow === 'data' && schema.tables.some(x => x.owner === s.id && x.store === t.id)) {
      for (const table of schema.tables.filter(x => x.owner === s.id && x.store === t.id))
        payload.push({ title: table.name, rows: table.columns.map(c => [c.name, c.native]) })
      guarantees.push(['Access', 'Owner reads and writes its own schema'], ['Consistency', 'Strong within one transaction'], ['Protection', 'Least-privilege database role'])
    } else if (schema.stores.some(x => x.store === t.id || x.store === s.id)) {
      const store = schema.stores.some(x => x.store === t.id) ? t.id : s.id
      for (const card of schema.stores.filter(x => x.store === store)) payload.push({ title: card.title, rows: card.rows.map(r => [r[0], r[1]]) })
      const kind = schema.stores.find(x => x.store === store)!.kind
      guarantees.push(['Authority', kind === 'files' ? 'System of record for file contents' : 'Derived; can be rebuilt from its source'],
        ['Failure', kind === 'cache' ? 'Fall back to the database' : 'Retry with backoff'])
      if (kind === 'files') guarantees.push(['Access', 'Short-lived signed URL or service role'])
    } else {
      const api = schema.apis.find(x => x.service === t.id)
      if (api) for (const ep of api.endpoints) payload.push({ title: `${ep.method} ${ep.path}`, rows: [['request', ep.request], ['response', ep.response]] })
      guarantees.push(['Authentication', kinds.includes('client') && flow === 'media' ? 'Signed URL over TLS' : kinds[0] === 'client' ? 'Bearer access token over TLS' : kinds[1] === 'client' ? 'Reply to the authenticated caller' : 'Service identity (mTLS or token)'],
        ['Retries', 'Idempotent calls only, with backoff'], ['Failure', 'Deadline and circuit breaker'])
      if (flow === 'realtime') guarantees.unshift(['Delivery', 'Best effort; client resyncs after reconnect'])
    }
    return [{
      id: edgeId(e, i), number: i + 1, from: nodeName(s), to: nodeName(t), purpose: edgeText(e, s, t), protocol: protocolName(e), flow,
      style: async ? 'Asynchronous' : flow === 'realtime' ? 'Streaming' : 'Synchronous', guarantees, payload,
    }]
  })
}
