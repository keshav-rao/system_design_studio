// Operation flows: the important end-to-end behaviours, as ordered steps over the
// design's real connections, each with the data that step carries.
import { edgeText, flowOf, isAsync, nodeName, protocolTag, shapeOf, type DiagramEdge, type DiagramNode, type Flow } from '../diagram/model.ts'
import { contractsFor } from './contracts.ts'
import type { Column, SchemaModel } from './schemaModel.ts'

export interface FlowStep {
  from: string; to: string; purpose: string; flow: Flow
  /** Connection number in the architecture diagram; null when the design lacks this link. */
  number: number | null
  tag: string; subject: string; rows: [string, string][]; footer: string
}
export interface OperationFlow { id: string; title: string; steps: FlowStep[]; note: string }

type Role = { match: RegExp; not?: RegExp; kind?: string }
const ROLES: Record<string, Role> = {
  client: { match: /./, kind: 'client' },
  gateway: { match: /./, not: /websocket/, kind: 'gateway' },
  cdn: { match: /./, not: /frontend|hosting/, kind: 'cdn' },
  broker: { match: /./, not: /dead.?letter|dlq/, kind: 'queue' },
  cache: { match: /./, kind: 'cache' },
  warehouse: { match: /./, kind: 'warehouse' },
  db: { match: /./, not: /search|index|elastic|message/, kind: 'database' },
  raw: { match: /raw|original/, kind: 'bucket' },
  published: { match: /publish|transcoded|hls/, kind: 'bucket' },
  push: { match: /./, kind: 'external' },
  websocket: { match: /websocket/ },
  upload: { match: /upload service/ }, moderation: { match: /moderat/ }, transcode: { match: /transcod/, kind: 'worker' },
  packaging: { match: /packag/ }, play: { match: /playback session/ }, entitlement: { match: /entitle/ },
  watch: { match: /watch service/ }, ingestion: { match: /ingestion/ }, analytics: { match: /analytics/, kind: 'vm' },
  recommend: { match: /recommend/ }, swipe: { match: /swipe/ }, matching: { match: /matching/ }, notification: { match: /notif/ },
  booking: { match: /booking|reservation|seat hold/ },
  payment: { match: /payment service|payment & refund/ },
  ticket: { match: /ticket.*verif|ticket service|\bqr\b/ },
  venue: { match: /venue|seat inventory/ },
  chat: { match: /chat service/ }, discovery: { match: /discovery service/ }, messages: { match: /message store/ }, geo: { match: /geo/ },
}
const SCRIPTS: { id: string; title: string; note: string; needs: string[]; steps: string }[] = [
  {
    id: 'publish', title: 'Creator upload, review, and publishing', needs: ['upload', 'raw', 'transcode'],
    steps: 'gateway>upload upload>client client>raw raw>broker broker>moderation moderation>broker broker>transcode transcode>packaging packaging>published',
    note: 'Original uploads stay private; only approved, packaged renditions are published for authorized CDN delivery.',
  },
  {
    id: 'playback', title: 'Authorized viewer playback', needs: ['play', 'cdn', 'published'],
    steps: 'client>gateway gateway>play play>entitlement entitlement>db play>watch watch>cache play>client client>cdn published>cdn cdn>client',
    note: 'Access is checked before a signed manifest is issued; the CDN delivers only published media.',
  },
  {
    id: 'insight', title: 'Viewing analytics and recommendations', needs: ['ingestion', 'broker'],
    steps: 'gateway>ingestion ingestion>broker broker>analytics analytics>warehouse broker>recommend recommend>cache',
    note: 'Analytics and recommendations run behind the broker, so they cannot slow down playback.',
  },
  {
    id: 'ticket-booking', title: 'Seat hold, payment & booking confirmation', needs: ['booking', 'payment', 'ticket'],
    steps: 'client>gateway gateway>booking booking>cache booking>db booking>payment payment>db payment>broker broker>ticket ticket>db broker>notification notification>push',
    note: 'PostgreSQL enforces uniqueness on active (event_id, seat_id) holds/bookings; payments use idempotency keys and a transactional outbox.',
  },
  {
    id: 'ticket-verify', title: 'Entrance QR ticket verification', needs: ['ticket', 'db'],
    steps: 'client>gateway gateway>ticket ticket>db ticket>broker broker>notification',
    note: 'Atomic single-use status transition (issued → scanned) prevents duplicate entry across concurrent scanners.',
  },
  {
    id: 'match', title: 'Mutual like and match', needs: ['swipe', 'matching'],
    steps: 'client>gateway gateway>swipe swipe>db swipe>broker broker>matching matching>db matching>notification notification>push',
    note: 'A unique pair key lets only one match exist for each pair of people.',
  },
  {
    id: 'discover', title: 'Finding nearby people', needs: ['discovery', 'geo'],
    steps: 'client>gateway gateway>discovery discovery>geo discovery>cache', note: 'The index and cache are derived and can be rebuilt.',
  },
  {
    id: 'message', title: 'Message delivery', needs: ['chat', 'websocket'],
    steps: 'gateway>chat chat>messages chat>websocket websocket>client', note: 'A message is stored before delivery is acknowledged.',
  },
]

const words = (s: string) => new Set(s.toLowerCase().match(/[a-z]{3,}/g) ?? [])
const overlap = (a: Set<string>, b: string) => [...words(b)].filter(w => [...a].some(x => x === w || (x.length > 4 && w.startsWith(x.slice(0, 5))))).length
const columnRows = (c: Column[]): [string, string][] => c.map(x => [x.name, x.native + (x.nullable ? '?' : '')])
const listRows = (s: string): [string, string][] => s.split(',').map(x => x.trim()).filter(x => x && x !== '-').map(x => [x, ''])
/** A card stays readable: the rest is in the Data & contracts sheets. */
const cap = (rows: [string, string][], n = 7): [string, string][] => rows.length > n ? [...rows.slice(0, n - 1), [`and ${rows.length - n + 1} more`, '']] : rows

function carries(e: DiagramEdge, s: DiagramNode, t: DiagramNode, schema: SchemaModel, origins: Set<string>): { subject: string; rows: [string, string][] } {
  const text = words(edgeText(e, s, t))
  const best = <T,>(list: T[], describe: (x: T) => string) => list.reduce<T | null>((a, x) => a === null || overlap(text, describe(x)) > overlap(text, describe(a)) ? x : a, null)

  const events = schema.events.filter(x => (x.producers.includes(s.id) && x.broker === t.id) || (x.consumers.includes(t.id) && x.broker === s.id))
  if (events.length === 1) return { subject: `${events[0].name} (${events[0].topic})`, rows: columnRows(events[0].fields.slice(5)) }
  if (events.length) return { subject: `${events.length} event types`, rows: events.map(x => [x.name, x.topic]) }

  const tables = schema.tables.filter(x => x.owner === s.id && x.store === t.id && !x.name.endsWith('_outbox'))
  if (tables.length) {
    const table = best(tables, x => x.name.replace(/_/g, ' '))!
    return tables.length === 1 || overlap(text, table.name.replace(/_/g, ' '))
      ? { subject: `Table ${table.name}`, rows: columnRows(table.columns) }
      : { subject: `${tables.length} tables it owns`, rows: tables.map(x => [x.name, `${x.columns.length} columns`]) }
  }
  const store = schema.stores.filter(x => x.store === t.id).length ? t.id : s.id
  const cards = schema.stores.filter(x => x.store === store)
  // A queue or bucket feeding a service moves files; keys and layouts describe them.
  if (cards.length) {
    const card = best(cards, x => `${x.title} ${x.rows.flat().join(' ')}`)!
    const owner = new RegExp(/watch/i.test(nodeName(s)) ? '^(video|user):' : /recommend/i.test(nodeName(s)) ? '^rec:' : '.')
    const rows = card.rows.filter(r => card.kind !== 'cache' || owner.test(r[0]))
    return { subject: card.kind === 'files' ? 'Object layout' : card.kind === 'cache' ? 'Keys' : card.title, rows: (rows.length ? rows : card.rows).map(r => [r[0], r[1]]) }
  }
  const called = schema.apis.find(x => x.service === t.id)
  if (called) {
    const ep = best(called.endpoints, x => `${x.path} ${x.request} ${x.method === 'GET' ? 'read request' : 'create submit update'}`)!
    return { subject: `${ep.method} ${ep.path}`, rows: listRows(ep.request) }
  }
  const answered = shapeOf(t) === 'client' ? schema.apis.find(x => x.service === s.id) : undefined
  if (answered) {
    const ep = best(answered.endpoints, x => `${x.path} ${x.response}`)!
    return { subject: `Response to ${ep.method} ${ep.path}`, rows: listRows(ep.response) }
  }
  // Media leaving a CDN has the layout of the bucket behind it.
  const cdn = [s, t].find(n => shapeOf(n) === 'cdn')
  const files = cdn && schema.stores.find(x => x.kind === 'files' && origins.has(`${cdn.id}|${x.store}`))
  if (files) return { subject: 'Media files', rows: files.rows.map(r => [r[0], r[1]]) }
  const about = schema.tables.find(x => x.name.split('_').some(w => w.length > 6 && text.has(w)))
  return about ? { subject: `Described by table ${about.name}`, rows: columnRows(about.columns) } : { subject: '', rows: [] }
}

export function buildFlows(nodes: DiagramNode[], edges: DiagramEdge[], schema: SchemaModel): OperationFlow[] {
  const text = (n: DiagramNode) => `${n.id} ${n.slug} ${n.label ?? ''}`.toLowerCase().replace(/[_-]/g, ' ')
  const find = (role: string) => {
    const r = ROLES[role]
    return nodes.find(n => (!r.kind || shapeOf(n) === r.kind) && r.match.test(text(n)) && !r.not?.test(text(n)))
  }
  const contracts = new Map(contractsFor(nodes, edges, schema).map(c => [c.number - 1, c]))
  const byId = new Map(nodes.map(n => [n.id, n]))
  const origins = new Set(edges.flatMap(e => [`${e.source_id}|${e.target_id}`, `${e.target_id}|${e.source_id}`]))

  const real = (i: number): FlowStep => {
    const e = edges[i]
    const s = byId.get(e.source_id)!
    const t = byId.get(e.target_id)!
    const c = contracts.get(i)!
    const { subject, rows } = carries(e, s, t, schema, origins)
    // With no payload schema, the rules of the connection are the useful content.
    return {
      from: s.id, to: t.id, purpose: edgeText(e, s, t), flow: flowOf(e, s, t), number: i + 1, tag: protocolTag(e), subject,
      rows: cap(rows.length ? rows : c.guarantees.slice(1)),
      footer: [isAsync(e, s, t) ? 'Asynchronous' : c.style, c.guarantees[0]?.join(': ')].filter(Boolean).join(' · '),
    }
  }
  const missing = (s: DiagramNode, t: DiagramNode): FlowStep => ({
    from: s.id, to: t.id, purpose: 'Connection missing in this design', flow: 'request', number: null, tag: '', subject: '',
    rows: [], footer: 'Add this connection or confirm another path',
  })

  const flows: OperationFlow[] = []
  for (const script of SCRIPTS) {
    if (!script.needs.every(find)) continue
    const steps = script.steps.split(' ').flatMap(pair => {
      const [s, t] = pair.split('>').map(find)
      if (!s || !t) return []
      const i = edges.findIndex(e => e.source_id === s.id && e.target_id === t.id)
      return [i < 0 ? missing(s, t) : real(i)]
    })
    // A gateway passes on what it receives, so its inbound call is the next step's call.
    steps.forEach((s, k) => {
      const next = steps[k + 1]
      if (s.subject || s.number === null || !next?.subject || next.from !== s.to || shapeOf(byId.get(s.to)!) !== 'gateway') return
      s.subject = next.subject
      s.rows = next.rows
    })
    // A script that mostly misses is not how this design works.
    if (steps.filter(x => x.number !== null).length * 2 > steps.length) flows.push({ id: script.id, title: script.title, steps, note: script.note })
  }
  if (flows.length) return flows

  // Unknown product: follow the requests inward from the entry point, then the events.
  const usable = edges.map((_, i) => i).filter(i => {
    const [s, t] = [byId.get(edges[i].source_id), byId.get(edges[i].target_id)]
    return s && t && s !== t && shapeOf(s) !== 'band' && shapeOf(t) !== 'band'
  })
  const async = (i: number) => isAsync(edges[i], byId.get(edges[i].source_id)!, byId.get(edges[i].target_id)!)
  const sync = usable.filter(i => !async(i))
  const targets = new Set(sync.map(i => edges[i].target_id))
  const start = find('client') ?? nodes.find(n => sync.some(i => edges[i].source_id === n.id) && !targets.has(n.id)) ?? byId.get(edges[sync[0]]?.source_id)
  const order: number[] = []
  const seen = new Set<string>()
  const queue = start ? [start.id] : []
  while (queue.length) {
    const id = queue.shift()!
    if (seen.has(id)) continue
    seen.add(id)
    for (const i of sync) if (edges[i].source_id === id) { order.push(i); queue.push(edges[i].target_id) }
  }
  const rest = sync.filter(i => !order.includes(i))
  if (order.length + rest.length) flows.push({ id: 'request', title: 'Primary request path', steps: [...order, ...rest].map(real), note: 'Steps follow the connections inward from the entry point.' })
  const events = usable.filter(async).sort((a, b) => Number(shapeOf(byId.get(edges[a].source_id)!) === 'queue') - Number(shapeOf(byId.get(edges[b].source_id)!) === 'queue'))
  if (events.length) flows.push({ id: 'events', title: 'Background work', steps: events.map(real), note: 'Events are processed independently of the request that caused them.' })
  return flows
}
