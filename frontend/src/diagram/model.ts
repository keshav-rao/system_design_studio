// Semantics of a diagram: which swimlane a component belongs to, which shape it
// is drawn with, and what an arrow says. No geometry lives here.

import { isAsset } from './assets.ts'

export interface DiagramNode {
  id: string
  slug: string
  label?: string | null
  category?: string | string[]
  layer?: string
  replicas?: number
  rationale?: string | null
  config?: Record<string, unknown>
}

export interface DiagramEdge {
  id?: string
  source_id: string
  target_id: string
  protocol?: string | null
  label?: string | null
}

export type ShapeKind =
  | 'client' | 'cdn' | 'gateway' | 'vm' | 'worker' | 'queue'
  | 'database' | 'warehouse' | 'cache' | 'bucket' | 'external' | 'band' | 'asset'

export const LANES = [
  'Client',
  'Edge & Gateways',
  'Core Microservices',
  'Async & Workers',
  'Data & External',
] as const

const tokens = (n: DiagramNode) => `${n.id} ${n.slug} ${n.label ?? ''}`.toLowerCase()
export const categoryOf = (n: DiagramNode) => (Array.isArray(n.category) ? n.category.join(' ') : n.category ?? '').toLowerCase()

export const nodeName = (n: DiagramNode) => n.label || n.slug.replace(/-/g, ' ')

export function shapeOf(n: DiagramNode): ShapeKind {
  if (isAsset(n.slug)) return 'asset'
  const key = tokens(n)
  const name = `${n.slug} ${n.label ?? ''}`.toLowerCase()
  const cat = categoryOf(n)
  const layer = (n.layer ?? '').toLowerCase()
  if (layer === 'observability' || cat === 'observability') return 'band'
  if (/\b(fcm|apns|webpush|twilio|sendgrid|stripe|paypal)\b|push provider|push services|payment[- ]provider/.test(name)) return 'external'
  if (/websocket|api[- ]gateway|load[- ]balancer|reverse proxy|\bwaf\b|firewall|\bdns\b/.test(name)) return 'gateway'
  if (layer === 'client' || cat === 'client' || /(mobile|web|tv)[- ](app|client)\b|browser/.test(name)) return 'client'
  if (cat === 'hosting' || cat === 'cdn' || /\bcdn\b|cloudfront/.test(name)) return 'cdn'
  if (layer === 'gateway' || layer === 'edge' || cat === 'gateway' || cat === 'network') return 'gateway'
  // A service named after a store ("Search Service") is still a service.
  const isService = layer === 'application' || layer === 'security' || /\bservice\b/.test(name)
  // Before the store checks: the catalog files workers such as Celery under the async layer.
  if (!isService && /worker|transcod|packag|thumbnail/.test(name)) return 'worker'
  if (!isService) {
    if (layer === 'storage' || cat === 'storage' || /\bs3\b|object[- ]storage|\bblob\b/.test(name)) return 'bucket'
    if (cat === 'cache' || /redis|memcached/.test(name)) return 'cache'
    if (cat === 'analytics' || /clickhouse|warehouse|olap|bigquery|snowflake|redshift|big data/.test(name)) return 'warehouse'
    if (layer === 'data' || cat === 'database' || cat === 'search') return 'database'
    if (layer === 'async' || /queue|streaming/.test(cat) || /kafka|rabbitmq|\bsqs\b|event broker|dead.?letter/.test(name)) return 'queue'
  }
  if (/worker|transcod|packag|thumbnail/.test(key)) return 'worker'
  return 'vm'
}

/** Strict swimlane (0-4): request flow runs left to right through these. */
export function laneOf(n: DiagramNode): number {
  // A library shape belongs wherever its name says; telemetry symbols go with the workers.
  if (isAsset(n.slug)) {
    const lane = laneOf({ ...n, id: '', slug: (n.label ?? '').toLowerCase() || 'shape' })
    return lane < 0 ? 3 : lane
  }
  switch (shapeOf(n)) {
    case 'client': return 0
    case 'cdn': case 'gateway': return 1
    case 'worker': case 'queue': return 3
    case 'bucket': case 'cache': case 'database': case 'warehouse': case 'external': return 4
    case 'band': return -1
    default:
      return /transcod|recommend|analytics|notification|ingestion|moderation|matching|worker|scheduler|consumer/.test(tokens(n))
        ? 3 : 2
  }
}

const GENERIC = /^(data flow|data|request|connection|api|routing)?$/i

/** The words printed on an arrow. Falls back to the protocol when a design gives none. */
export function edgeText(e: DiagramEdge, s: DiagramNode, t: DiagramNode): string {
  let raw = (e.label ?? '').trim()
  if (e.protocol && raw.toLowerCase().startsWith(`${e.protocol.toLowerCase()}:`)) raw = raw.slice(e.protocol.length + 1).trim()
  if (raw.toLowerCase() === (e.protocol ?? '').toLowerCase()) raw = ''
  if (!GENERIC.test(raw)) return raw
  const from = shapeOf(s)
  const to = shapeOf(t)
  if (to === 'queue') return 'Publish event'
  if (from === 'queue') return 'Consume event'
  if (to === 'bucket') return from === 'cdn' ? 'Origin fetch on miss' : 'Store / fetch objects'
  if (from === 'bucket' && to === 'cdn') return 'Serve origin content'
  if (to === 'cache') return 'Cache lookup'
  if (to === 'warehouse') return 'Write analytics'
  if (to === 'database') return /search|geo|elastic/.test(tokens(t)) ? 'Query index' : 'Read / write records'
  if (to === 'external') return 'Deliver via provider'
  if (to === 'cdn') return 'Fetch static & media'
  if (from === 'cdn') return 'Deliver cached content'
  if (to === 'client') return /websocket/.test(tokens(s)) ? 'Live updates' : 'Return response'
  if (from === 'client') return 'API request'
  if (/websocket/.test(tokens(t))) return 'Push live updates'
  if (/auth/.test(tokens(t))) return 'Verify identity'
  if (from === 'gateway') return 'Route request'
  if (/notification/.test(tokens(t))) return 'Send alert'
  return /grpc/i.test(e.protocol ?? '') ? 'gRPC call' : 'Service call'
}

export const isAsync = (e: DiagramEdge, s: DiagramNode, t: DiagramNode) =>
  shapeOf(s) === 'queue' || shapeOf(t) === 'queue' || /kafka|amqp/i.test(e.protocol ?? '')

export type Flow = 'request' | 'data' | 'event' | 'media' | 'realtime' | 'external'
export const FLOWS: Record<Flow, { color: string; name: string }> = {
  request: { color: '#334155', name: 'Request / response' },
  data: { color: '#2563a8', name: 'Database & cache' },
  event: { color: '#c2410c', name: 'Event' },
  media: { color: '#4d7c0f', name: 'Files & media' },
  realtime: { color: '#7c3aed', name: 'Realtime' },
  external: { color: '#be123c', name: 'External provider' },
}

/** What kind of traffic a connection carries; decides its colour. */
export function flowOf(e: DiagramEdge, s: DiagramNode, t: DiagramNode): Flow {
  const ends = [shapeOf(s), shapeOf(t)]
  if (isAsync(e, s, t)) return 'event'
  if (ends.includes('external')) return 'external'
  if (ends.includes('bucket') || ends.includes('cdn') && /hosting|vercel|netlify|render|pages/.test(`${s.slug} ${t.slug} ${categoryOf(s)} ${categoryOf(t)}`.toLowerCase()) === false) return 'media'
  if (ends[1] === 'database' || ends[1] === 'cache' || ends[1] === 'warehouse') return 'data'
  if (/websocket|wss?$/i.test(e.protocol ?? '') || /websocket/i.test(`${s.slug} ${t.slug}`)) return 'realtime'
  return 'request'
}

/** Short protocol name for an arrow's tag; empty when the design does not say. */
export function protocolTag(e: DiagramEdge): string {
  const p = (e.protocol ?? '').trim()
  return /^(http\/rest|https?|http\/[123](\.\d)?)$/i.test(p) ? 'HTTPS' : p.slice(0, 12)
}

/** "Read original" drawn worker→bucket looks like a write; draw the way bytes move. */
export const readsFromStorage = (e: DiagramEdge, t: DiagramNode) =>
  shapeOf(t) === 'bucket' && /^(read|fetch|download|pull|origin fetch)\b(?!\s*\/)/i.test((e.label ?? '').trim())

export function wrapText(text: string, max: number, limit = 3): string[] {
  const lines: string[] = []
  for (const word of text.split(/\s+/).filter(Boolean)) {
    const last = lines[lines.length - 1]
    if (last !== undefined && `${last} ${word}`.length <= max) lines[lines.length - 1] = `${last} ${word}`
    else lines.push(word)
  }
  const fitted = lines.map(l => (l.length > max + 6 ? `${l.slice(0, max + 5)}…` : l))
  if (fitted.length <= limit) return fitted
  const kept = fitted.slice(0, limit)
  kept[limit - 1] = `${kept[limit - 1].replace(/[.,;·/]$/, '')}…`
  return kept
}
