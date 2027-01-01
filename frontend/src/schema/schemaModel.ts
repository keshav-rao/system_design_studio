// Derives every schema in a design (tables, events, APIs, keys, files, indexes) from
// its real components and connections. Nothing is listed without an owner in the design.
import { edgeText, nodeName, shapeOf, type DiagramEdge, type DiagramNode } from '../diagram/model.ts'
import type { BoardInfo } from './edits.ts'
import { BLUEPRINTS, BUCKETS, CONSUMES, INDEXES, SOURCE_EVENTS, WAREHOUSE, type Blueprint } from './blueprints.ts'

export interface Column {
  name: string; type: string; native: string
  pk: boolean; unique: boolean; nullable: boolean; indexed: boolean
  ref?: string; options?: string[]
}
/** id: the board box that shows it; set once edits are applied. */
export interface Table { id?: string; name: string; context: string; owner: string; store: string; columns: Column[]; proposed: boolean }
/** enforced: a real foreign key. Otherwise a logical reference between services or stores. */
export interface Relation { from: string; column: string; to: string; optional: boolean; one: boolean; enforced: boolean }
export interface EventSchema { id?: string; name: string; topic: string; key: string; fields: Column[]; producers: string[]; consumers: string[]; broker: string; proposed: boolean }
export interface Endpoint { method: string; path: string; request: string; response: string }
export interface ServiceApi { id?: string; service: string; context: string; endpoints: Endpoint[]; callers: string[] }
export interface StoreCard { id?: string; store: string; kind: 'cache' | 'files' | 'index' | 'warehouse'; title: string; rows: [string, string, string][] }
export type Engine = 'postgresql' | 'mysql' | 'mongodb' | 'dynamodb' | 'cassandra'
export interface SchemaModel {
  tables: Table[]; relations: Relation[]; events: EventSchema[]; apis: ServiceApi[]; stores: StoreCard[]
  engines: Record<string, Engine>; assumptions: string[]
  /** Reasons written by a person, by connection id. */
  whys?: Record<string, string>
  board?: BoardInfo
}
export interface DomainEntity { name: string; attributes: string[]; relationships: string[] }

const NATIVE: Record<Engine, Record<string, string>> = {
  postgresql: { id: 'uuid', str: 'varchar(255)', text: 'text', int: 'integer', big: 'bigint', bool: 'boolean', ts: 'timestamptz', date: 'date', json: 'jsonb', money: 'numeric(18,2)', float: 'double precision' },
  mysql: { id: 'binary(16)', str: 'varchar(255)', text: 'text', int: 'int', big: 'bigint', bool: 'boolean', ts: 'datetime(6)', date: 'date', json: 'json', money: 'decimal(18,2)', float: 'double' },
  mongodb: { id: 'uuid', str: 'string', text: 'string', int: 'int', big: 'long', bool: 'bool', ts: 'date', date: 'date', json: 'object', money: 'decimal', float: 'double' },
  dynamodb: { id: 'S', str: 'S', text: 'S', int: 'N', big: 'N', bool: 'BOOL', ts: 'S (ISO 8601)', date: 'S (ISO 8601)', json: 'M', money: 'N', float: 'N' },
  cassandra: { id: 'uuid', str: 'text', text: 'text', int: 'int', big: 'bigint', bool: 'boolean', ts: 'timestamp', date: 'date', json: 'text', money: 'decimal', float: 'double' },
}
const EVENT_TYPES: Record<string, string> = { id: 'uuid', str: 'string', text: 'string', int: 'int32', big: 'int64', bool: 'boolean', ts: 'timestamp', date: 'date', json: 'object', money: 'decimal', float: 'double' }
const ENVELOPE = 'event_id id pk, event_type str, schema_version int, occurred_at ts, trace_id str'

const key = (n: DiagramNode) => `${n.id} ${n.slug} ${n.label ?? ''}`.toLowerCase()
const named = (n: DiagramNode) => (n.label ?? n.slug).toLowerCase()
const snake = (s: string) => s.replace(/([a-z])([A-Z])/g, '$1_$2').toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '')

export function engineOf(n: DiagramNode): Engine | null {
  const k = key(n)
  if (/elastic|meili|vector|qdrant|neo4j|search.?index|geo.?index/.test(k)) return null
  if (/mongo/.test(k)) return 'mongodb'
  if (/dynamo/.test(k)) return 'dynamodb'
  if (/cassandra|scylla/.test(k)) return 'cassandra'
  if (/mysql|mariadb/.test(k)) return 'mysql'
  return 'postgresql'
}

export const parseEnvelope = () => parseColumns(ENVELOPE, EVENT_TYPES)

export function parseColumns(spec: string, types: Record<string, string>): Column[] {
  return spec.split(/,\s*/).map(part => {
    const [name, ...rest] = part.trim().split(/\s+/)
    const options = rest.find(r => r.startsWith('('))?.slice(1, -1).split('|')
    const ref = rest.find(r => r.startsWith('>'))?.slice(1)
    const type = options ? 'str' : ref ? 'id' : rest.find(r => r in types) ?? 'str'
    return {
      name, type, native: types[type] ?? type, options, ref,
      pk: rest.includes('pk'), unique: rest.includes('uq'), nullable: rest.includes('null'), indexed: rest.includes('ix'),
    }
  })
}

export function buildSchema(
  nodes: DiagramNode[], edges: DiagramEdge[],
  { context = '', entities = [] }: { context?: string; entities?: DomainEntity[] } = {},
): SchemaModel {
  const byId = new Map(nodes.map(n => [n.id, n]))
  const kind = new Map(nodes.map(n => [n.id, shapeOf(n)]))
  const name = (id: string) => nodeName(byId.get(id)!)
  const links = edges.filter(e => byId.has(e.source_id) && byId.has(e.target_id) && e.source_id !== e.target_id)
  const text = `${context} ${nodes.map(n => n.label ?? '').join(' ')}`.toLowerCase()
  const services = nodes.filter(n => ['vm', 'worker'].includes(kind.get(n.id)!))
  // A lone, unnamed application server stands for the whole product.
  const monolith = services.filter(n => kind.get(n.id) === 'vm')
  const undivided = monolith.length === 1 && !BLUEPRINTS.some(b => b.owner.test(named(monolith[0]))) ? monolith[0] : null

  const model: SchemaModel = { tables: [], relations: [], events: [], apis: [], stores: [], engines: {}, assumptions: [] }
  const databases = nodes.filter(n => kind.get(n.id) === 'database' && engineOf(n))
  for (const d of databases) model.engines[d.id] = engineOf(d)!
  const storesOf = (id: string) => links.filter(e => e.source_id === id && model.engines[e.target_id]).map(e => e.target_id)
  const blueprintsFor = (n: DiagramNode): Blueprint[] => n === undivided
    ? BLUEPRINTS.filter(b => b.topic?.test(text))
    : BLUEPRINTS.filter(b => b.owner.test(named(n)))
      // "User & Channel Service" must not also claim another context's narrower word.
      .filter((b, _, all) => !(b.id === 'subscription' && all.some(x => x.id === 'channel')))

  const owners: [DiagramNode, Blueprint][] = []
  const claimed = new Set<string>()
  for (const n of services) for (const b of blueprintsFor(n)) {
    if (claimed.has(b.id)) continue
    claimed.add(b.id)
    owners.push([n, b])
  }

  // ---- tables ----
  const addTable = (table: string, spec: string, n: DiagramNode, ctx: string, store: string, proposed = false) => {
    if (model.tables.some(t => t.name === table)) return
    model.tables.push({ name: table, context: ctx, owner: n.id, store, columns: parseColumns(spec, NATIVE[model.engines[store]]), proposed })
  }
  for (const [n, b] of owners) {
    const store = storesOf(n.id)[0]
    if (store) for (const [t, spec] of Object.entries(b.tables)) addTable(t, spec, n, b.context, store)
  }
  if (undivided && storesOf(undivided.id)[0]) {
    const store = storesOf(undivided.id)[0]
    for (const e of entities) {
      const columns = e.attributes.map(a => snake(a)).filter(a => a && a !== 'id')
      addTable(`${snake(e.name)}s`.replace(/ss$/, 's'), ['id id pk', ...new Set(columns.map(c => `${c} ${/_at$|date|time/.test(c) ? 'ts' : /count|quantity|number/.test(c) ? 'int' : 'str'} null`))].join(', '), undivided, 'Domain', store, true)
    }
  }
  // A service that reaches a database but matches nothing still owns something: say so openly.
  for (const n of services) for (const store of new Set(storesOf(n.id))) {
    if (model.tables.some(t => t.owner === n.id && t.store === store) && n !== undivided) continue
    if (n === undivided && model.tables.some(t => t.owner === n.id && t.context !== 'Identity')) continue
    if (model.tables.some(t => t.owner === n.id) && n !== undivided) continue
    addTable(`${snake(nodeName(n)).replace(/_(service|server|microservice|worker)s?$/, '')}_records`,
      'id id pk, owner_id id ix, status str, payload json, created_at ts, updated_at ts', n, nodeName(n), store, true)
  }
  // Publishing after a database write needs an outbox, or the two can disagree.
  for (const n of services) {
    const publishes = links.some(e => e.source_id === n.id && kind.get(e.target_id) === 'queue')
    const own = model.tables.find(t => t.owner === n.id)
    if (publishes && own) addTable(`${snake(own.context)}_outbox`, 'id id pk, aggregate_id id ix, event_type str, payload json, created_at ts, published_at ts null ix', n, own.context, own.store)
  }

  // ---- relations ----
  const tableOf = new Map(model.tables.map(t => [t.name, t]))
  for (const t of model.tables) {
    // Drop optional cross-domain FK columns (e.g., booking_id in food delivery, order_id in ticketing)
    // whose target table does not exist in this design.
    t.columns = t.columns.filter(c => !c.ref || !c.nullable || tableOf.has(c.ref))
  }
  for (const t of model.tables) for (const c of t.columns) {
    const target = c.ref ? tableOf.get(c.ref) : undefined
    if (!target) { delete c.ref; continue }
    const keyColumns = t.columns.filter(x => x.pk)
    const relational = ['postgresql', 'mysql'].includes(model.engines[t.store])
    model.relations.push({
      from: t.name, column: c.name, to: target.name, optional: c.nullable,
      one: c.unique || (c.pk && keyColumns.length === 1),
      enforced: relational && t.store === target.store && t.context === target.context,
    })
  }
  for (const t of model.tables) for (const c of t.columns) {
    // A reference has the type of the key it points at.
    const target = c.ref ? tableOf.get(c.ref)?.columns.find(x => x.pk) : undefined
    if (target) { c.type = target.type; c.native = NATIVE[model.engines[t.store]][target.type] }
  }

  // ---- events ----
  const queues = nodes.filter(n => kind.get(n.id) === 'queue' && !/dead.?letter|\bdlq\b/.test(key(n)))
  const addEvent = (broker: string, ev: string, fields: string, producer: string, proposed = false) => {
    const found = model.events.find(e => e.name === ev && e.broker === broker)
    if (found) { if (!found.producers.includes(producer)) found.producers.push(producer); return }
    const columns = parseColumns(fields, EVENT_TYPES)
    model.events.push({
      name: ev, topic: `${snake(ev).replace(/_/g, '-')}.v1`, key: columns.find(c => /_id$/.test(c.name))?.name ?? 'event_id',
      fields: [...parseColumns(ENVELOPE, EVENT_TYPES), ...columns], producers: [producer], consumers: [], broker, proposed,
    })
  }
  const inferName = (e: DiagramEdge, s: DiagramNode) => {
    const label = edgeText(e, byId.get(e.source_id)!, byId.get(e.target_id)!)
    const words = label.replace(/publish|consume|emit|event(s)?|after.*$|with.*$/gi, ' ').match(/[A-Za-z]+/g)?.slice(0, 3) ?? []
    const base = words.length ? words : nodeName(s).replace(/service|server/gi, '').match(/[A-Za-z]+/g)?.slice(0, 2) ?? ['Domain']
    return `${base.map(w => w[0].toUpperCase() + w.slice(1)).join('')}Event`
  }
  for (const q of queues) {
    for (const e of links.filter(x => x.target_id === q.id && kind.get(x.source_id) !== 'band')) {
      const s = byId.get(e.source_id)!
      const special = SOURCE_EVENTS.find(x => x.source.test(key(s)) && x.label.test((e.label ?? '').toLowerCase()))
      if (special) { addEvent(q.id, special.name, special.fields, s.id); continue }
      const produced = owners.filter(([n]) => n === s).flatMap(([, b]) => Object.entries(b.produces ?? {}))
      if (produced.length) produced.forEach(([ev, f]) => addEvent(q.id, ev, f, s.id))
      else addEvent(q.id, inferName(e, s), 'aggregate_id id, data json', s.id, true)
    }
    for (const e of links.filter(x => x.source_id === q.id)) {
      const t = byId.get(e.target_id)!
      // Dead-letter routing carries every event; telemetry reads metrics, not messages.
      if (['queue', 'band'].includes(kind.get(t.id)!)) continue
      const here = model.events.filter(x => x.broker === q.id)
      const wanted = CONSUMES.filter(([re]) => re.test(named(t))).flatMap(([, list]) => list)
      const matched = here.filter(x => wanted.includes(x.name))
      for (const ev of matched.length ? matched : here) if (!ev.consumers.includes(t.id)) ev.consumers.push(t.id)
    }
  }

  // ---- APIs ----
  for (const n of services) {
    const mine = owners.filter(([o]) => o === n).map(([, b]) => b)
    const endpoints = mine.flatMap(b => b.apis ?? []).map(a => {
      const [head, request, response] = a.split('|').map(x => x.trim())
      const [method, path] = head.split(' ')
      return { method, path, request, response }
    })
    const callers = [...new Set(links.filter(e => e.target_id === n.id && !['queue', 'bucket'].includes(kind.get(e.source_id)!)).map(e => e.source_id))]
    if (endpoints.length && callers.length) model.apis.push({ service: n.id, context: mine[0].context, endpoints, callers })
  }

  // ---- caches, files, indexes, warehouse ----
  for (const n of nodes) {
    const k = key(n)
    const users = new Set(links.filter(e => e.target_id === n.id).map(e => e.source_id))
    if (kind.get(n.id) === 'cache') {
      const rows = owners.filter(([o]) => users.has(o.id)).flatMap(([, b]) => b.cache ?? []).map(c => c.split('|').map(x => x.trim()))
        .map(([a, v, ttl, note]) => [a, v, `TTL ${ttl}. ${note}`] as [string, string, string])
      model.stores.push({ store: n.id, kind: 'cache', title: 'Key space', rows: rows.length ? rows : [['{service}:{entity}:{id}', 'Serialized entity', 'TTL 5 min. Cache-aside (proposed)']] })
    } else if (kind.get(n.id) === 'bucket') {
      const ticketing = /\b(seatflow|ticket(s|ing)?|event booking|venue)\b/i.test(text)
      const video = !ticketing && /\b(youtube|netflix|video streaming|video platform|transcod\w*|hls|mpeg[- ]?dash)\b/i.test(text)
      const rule = BUCKETS.find(([re], i) => {
        if (i === BUCKETS.length - 1) return true
        if (i === 0) return ticketing && re.test(named(n))
        return video && re.test(named(n))
      })!
      model.stores.push({ store: n.id, kind: 'files', title: 'Object layout', rows: rule[1] })
    } else if (kind.get(n.id) === 'warehouse') {
      const names = model.events.filter(e => e.consumers.includes(n.id) || links.some(l => l.target_id === n.id && e.consumers.includes(l.source_id))).map(e => e.name).join(' ')
      const [, facts] = WAREHOUSE.find(([re]) => re.test(names))!
      for (const [table, spec] of Object.entries(facts)) model.stores.push({
        store: n.id, kind: 'warehouse', title: table,
        rows: spec.split(/,\s(?=\w+ )/).map(c => { const [a, ...b] = c.split(' '); return [a, b.join(' '), a === 'event_date' ? 'Partition key' : ''] as [string, string, string] }),
      })
    } else if (kind.get(n.id) === 'database' && !engineOf(n)) {
      const [, index, spec] = INDEXES.find(([re]) => re.test(k)) ?? INDEXES.find(([, name]) => name === 'documents')!
      model.stores.push({ store: n.id, kind: 'index', title: index, rows: spec.split(', ').map((c, i) => { const [a, b] = c.split(' '); return [a, b, i ? '' : 'Document ID'] as [string, string, string] }) })
    }
  }

  if (model.tables.some(t => t.proposed)) model.assumptions.push('Tables marked "proposed" are placeholders: the design does not say what these services store.')
  if (model.relations.some(r => !r.enforced)) model.assumptions.push('Dashed links are logical references: services own their schemas, so no foreign key crosses a context or store.')
  if (model.events.length) model.assumptions.push('Delivery is at least once. Consumers deduplicate on event_id; producers with a database publish through their outbox table.')
  const shared = databases.filter(d => new Set(model.tables.filter(t => t.store === d.id).map(t => t.context)).size > 1)
  for (const d of shared) model.assumptions.push(`${name(d.id)} is one cluster holding a separate schema per context.`)
  return model
}
