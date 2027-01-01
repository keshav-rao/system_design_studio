// A person's own changes to the schema boxes. Edits are applied to the schema itself, so the
// board, SQL, exports and agent package all show the same thing.
import { shapeOf, type DiagramEdge, type DiagramNode } from '../diagram/model.ts'
import type { LldAttribute, LldClass, LldMethod, LldModel, LldStereotype } from '../lld/lldModel.ts'
import type { WorkflowEdge, WorkflowEdgeStyle, WorkflowModel, WorkflowNode, WorkflowNodeKind } from '../workflow/workflowModel.ts'
import { engineOf, parseEnvelope, type Column, type SchemaModel, type StoreCard } from './schemaModel.ts'

export type ColumnText = { name: string; native: string; pk: boolean; unique: boolean; nullable: boolean; indexed: boolean; ref?: string; options?: string[] }
export type FieldText = { name: string; native: string; nullable: boolean }
export type WorkflowBranch = { id: string; to: string; label: string; style: WorkflowEdgeStyle }
export type Content =
  | { kind: 'table'; name: string; context: string; owner: string; store: string; columns: ColumnText[] }
  | { kind: 'event'; name: string; topic: string; key: string; broker: string; producers: string[]; consumers: string[]; fields: FieldText[] }
  | { kind: 'api'; service: string; endpoints: { method: string; path: string; request: string; response: string }[] }
  | { kind: 'store'; store: string; type: StoreCard['kind']; title: string; rows: [string, string, string][] }
  | { kind: 'lld'; name: string; stereotype: LldStereotype; pattern: string; module: string; notes: string; attributes: LldAttribute[]; methods: LldMethod[] }
  | { kind: 'workflow'; flowId: string; label: string; subtitle: string; nodeKind: WorkflowNodeKind; notes: string; branches: WorkflowBranch[] }
  | { kind: 'note'; title: string; text: string }
  | { kind: 'frame'; title: string; why: string }
  | { kind: 'why'; text: string }
/** Box id to new content; null means deleted. Ids starting with "new:" were added by hand. */
export type Edits = Record<string, Content | null>
export type BoardInfo = { hidden: string[]; frames: Record<string, { title: string; why: string }>; notes: { id: string; title: string; text: string }[] }

export const tableId = (name: string) => `data:${name}`
export const eventId = (broker: string, name: string) => `events:${broker}:${name}`
export const apiId = (service: string) => `apis:${service}`
export const storeId = (store: string, title: string) => `stores:${store}:${title}`
export const METHODS = ['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'WS']

/** Types appear in SQL, so only type-like text may pass. */
export const isType = (s: string) => /^[A-Za-z][\w ]*(\([\w, ]*\))?[\w ]*$/.test(s) && s.length <= 60
const str = (v: unknown, max = 200) => (typeof v === 'string' ? v.replace(/[\u0000-\u001f]+/g, ' ').slice(0, max).trim() : '')
const list = (v: unknown, max = 200): unknown[] => (Array.isArray(v) ? v.slice(0, max) : [])

function inferType(native: string): string {
  const n = native.toLowerCase()
  if (/uuid|binary\(16\)/.test(n)) return 'id'
  if (/^(big|long|int64)/.test(n)) return 'big'
  if (/int/.test(n)) return 'int'
  if (/bool/.test(n)) return 'bool'
  if (/time/.test(n)) return 'ts'
  if (/^date/.test(n)) return 'date'
  if (/json|object|map/.test(n)) return 'json'
  if (/numeric|decimal|money/.test(n)) return 'money'
  if (/float|double|real/.test(n)) return 'float'
  return /text/.test(n) ? 'text' : 'str'
}

/** Accepts stored or imported data of any shape and returns only what is safe to draw. */
export function cleanContent(value: unknown): Content | null {
  const v = value as Record<string, unknown> | null
  if (!v || typeof v !== 'object') return null
  const columns = (x: unknown) => {
    const seen = new Set<string>()
    return list(x).flatMap(c => {
      const o = (c ?? {}) as Record<string, unknown>
      const name = str(o.name, 60)
      if (!name || seen.has(name)) return []
      seen.add(name)
      const native = str(o.native, 60)
      return [{ name, native: isType(native) ? native : 'text', pk: o.pk === true, unique: o.unique === true, nullable: o.nullable === true && o.pk !== true, indexed: o.indexed === true, ...(str(o.ref, 60) ? { ref: str(o.ref, 60) } : {}), ...(list(o.options).length ? { options: list(o.options, 40).map(p => str(p, 60)).filter(Boolean) } : {}) }]
    })
  }
  const LLD_STEREOTYPES: LldStereotype[] = ['interface', 'service', 'repository', 'entity', 'strategy', 'enum', 'controller']
  const WF_KINDS: WorkflowNodeKind[] = ['screen', 'decision', 'action', 'system', 'terminal']
  const vis = (x: unknown): '+' | '-' | '#' => (x === '+' || x === '-' || x === '#' ? x : '+')
  const multiline = (x: unknown, max: number) => (typeof x === 'string' ? x.replace(/[\u0000-\u0009\u000b-\u001f]/g, ' ').slice(0, max) : '')
  switch (v.kind) {
    case 'table': return { kind: 'table', name: str(v.name, 60) || 'untitled', context: str(v.context, 60).replace(/\|/g, '/') || 'General', owner: str(v.owner), store: str(v.store), columns: columns(v.columns) }
    case 'event': return { kind: 'event', name: str(v.name, 60) || 'Untitled', topic: str(v.topic, 80), key: str(v.key, 60), broker: str(v.broker), producers: list(v.producers).map(x => str(x)), consumers: list(v.consumers).map(x => str(x)), fields: columns(v.fields).map(({ name, native, nullable }) => ({ name, native, nullable })) }
    case 'api': return { kind: 'api', service: str(v.service), endpoints: list(v.endpoints).map(e => { const o = (e ?? {}) as Record<string, unknown>; return { method: METHODS.includes(String(o.method)) ? String(o.method) : 'GET', path: str(o.path) || '/', request: str(o.request, 300) || '-', response: str(o.response, 300) || '204 No Content' } }) }
    case 'store': return { kind: 'store', store: str(v.store), type: (['cache', 'files', 'index', 'warehouse'] as const).find(t => t === v.type) ?? 'cache', title: str(v.title, 80) || 'Untitled', rows: list(v.rows).map(r => [0, 1, 2].map(i => str(list(r)[i], 160)) as [string, string, string]).filter(r => r.some(Boolean)) }
    case 'lld': return {
      kind: 'lld',
      name: str(v.name, 60) || 'CustomService',
      stereotype: LLD_STEREOTYPES.find(s => s === v.stereotype) ?? 'service',
      pattern: str(v.pattern, 80) || 'Service Layer',
      module: str(v.module, 80) || 'domain',
      notes: typeof v.notes === 'string' ? v.notes.replace(/[\u0000-\u0009\u000b-\u001f]/g, ' ').slice(0, 800) : '',
      attributes: list(v.attributes, 30).map(a => {
        const o = (a ?? {}) as Record<string, unknown>
        return { visibility: vis(o.visibility), name: str(o.name, 60) || 'field', type: str(o.type, 80) || 'string' }
      }),
      methods: list(v.methods, 30).map(m => {
        const o = (m ?? {}) as Record<string, unknown>
        return { visibility: vis(o.visibility), signature: str(o.signature, 120) || 'execute()', returnType: str(o.returnType, 80) || 'void' }
      }),
    }
    case 'workflow': return {
      kind: 'workflow',
      flowId: str(v.flowId, 60) || 'auth',
      label: multiline(v.label, 120).trim() || 'Workflow step',
      subtitle: multiline(v.subtitle, 280),
      nodeKind: WF_KINDS.find(k => k === v.nodeKind) ?? 'action',
      notes: multiline(v.notes, 800),
      branches: list(v.branches, 30).map((b, i) => {
        const o = (b ?? {}) as Record<string, unknown>
        return {
          id: str(o.id, 120) || `b-${i}`,
          to: str(o.to, 120),
          label: str(o.label, 80),
          style: (o.style === 'dashed' ? 'dashed' : 'solid') as WorkflowEdgeStyle,
        }
      }).filter(b => b.to),
    }
    case 'note': return { kind: 'note', title: str(v.title, 120) || 'Note', text: typeof v.text === 'string' ? v.text.replace(/[\u0000-\u0009\u000b-\u001f]/g, ' ').slice(0, 4000) : '' }
    case 'frame': return { kind: 'frame', title: str(v.title, 120) || 'Untitled', why: str(v.why, 600) }
    case 'why': return { kind: 'why', text: str(v.text, 600) }
    default: return null
  }
}
export function cleanEdits(value: unknown): Edits {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return {}
  return Object.fromEntries(Object.entries(value).slice(0, 3000).flatMap(([id, c]): [string, Content | null][] => {
    if (c === null) return [[id, null]]
    const content = cleanContent(c)
    return content ? [[id, content]] : []
  }))
}

export function applyEdits(base: SchemaModel, edits: Edits, nodes: DiagramNode[]): SchemaModel {
  const ids = new Set(nodes.map(n => n.id))
  const kindOf = new Map(nodes.map(n => [n.id, shapeOf(n)]))
  const clean = cleanEdits(edits)
  const of = <K extends Content['kind']>(id: string, kind: K) => {
    const c = clean[id]
    return c && c.kind === kind ? c as Extract<Content, { kind: K }> : undefined
  }
  const added = Object.keys(clean).filter(id => id.startsWith('new:'))
  const engines = { ...base.engines }
  for (const n of nodes) if (kindOf.get(n.id) === 'database') { const e = engineOf(n); if (e) engines[n.id] = e }

  // ---- tables ----
  const taken = new Set<string>()
  const unique = (name: string) => { let n = name; for (let i = 2; taken.has(n); i++) n = `${name}_${i}`; taken.add(n); return n }
  const renamed = new Map<string, string>()
  const column = (c: ColumnText, old?: Column): Column => ({ ...c, type: old && old.native === c.native ? old.type : inferType(c.native) })
  const tables = [
    ...base.tables.flatMap(t => {
      const id = tableId(t.name)
      if (clean[id] === null) return []
      const e = of(id, 'table')
      if (!e) { renamed.set(t.name, unique(t.name)); return [{ ...t, id, name: renamed.get(t.name)!, columns: t.columns.map(c => ({ ...c })) }] }
      renamed.set(t.name, unique(e.name))
      return [{ id, name: renamed.get(t.name)!, context: e.context, owner: ids.has(e.owner) ? e.owner : t.owner, store: engines[e.store] ? e.store : t.store, proposed: false, columns: e.columns.map(c => column(c, t.columns.find(o => o.name === c.name))) }]
    }),
    ...added.flatMap(id => {
      const e = of(id, 'table')
      return e && engines[e.store] && ids.has(e.owner) ? [{ id, name: unique(e.name), context: e.context, owner: e.owner, store: e.store, proposed: false, columns: e.columns.map(c => column(c)) }] : []
    }),
  ]
  const byName = new Map(tables.map(t => [t.name, t]))
  const relations: SchemaModel['relations'] = []
  for (const t of tables) for (const c of t.columns) {
    if (!c.ref) continue
    // A renamed table keeps everything that pointed at it.
    const target = byName.get(renamed.get(c.ref) ?? c.ref)
    const to = target?.columns.find(x => x.pk)
    if (!target || !to) { delete c.ref; continue }
    c.ref = target.name
    const keys = t.columns.filter(x => x.pk)
    const sql = ['postgresql', 'mysql'].includes(engines[t.store])
    relations.push({
      from: t.name, column: c.name, to: target.name, optional: c.nullable, one: c.unique || (c.pk && keys.length === 1),
      // A real foreign key needs one key column of the same type in the same schema.
      enforced: sql && t.store === target.store && t.context === target.context && c.native === to.native && target.columns.filter(x => x.pk).length === 1,
    })
  }

  // ---- events ----
  const fields = (c: FieldText[], old: Column[] = []): Column[] => c.map(f => ({ ...f, pk: false, unique: false, indexed: false, type: old.find(o => o.name === f.name && o.native === f.native)?.type ?? inferType(f.native) }))
  const envelope = parseEnvelope()
  const names = new Set<string>()
  const eventName = (n: string) => { let x = n; for (let i = 2; names.has(x); i++) x = `${n}${i}`; names.add(x); return x }
  const event = (id: string, e: Extract<Content, { kind: 'event' }>, old?: SchemaModel['events'][number]) => {
    const data = fields(e.fields.filter(f => !envelope.some(v => v.name === f.name)), old?.fields)
    const name = eventName(e.name)
    return {
      id, name, topic: e.topic || `${name.replace(/([a-z])([A-Z])/g, '$1-$2').toLowerCase()}.v1`, key: data.some(f => f.name === e.key) ? e.key : data[0]?.name ?? 'event_id',
      broker: ids.has(e.broker) ? e.broker : old?.broker ?? e.broker, producers: e.producers.filter(p => ids.has(p)), consumers: e.consumers.filter(p => ids.has(p)), proposed: false, fields: [...(old ? old.fields.slice(0, 5) : envelope), ...data],
    }
  }
  const events = [
    ...base.events.flatMap(v => {
      const id = eventId(v.broker, v.name)
      if (clean[id] === null) return []
      const e = of(id, 'event')
      return [e ? event(id, e, v) : { ...v, id, name: eventName(v.name) }]
    }),
    ...added.flatMap(id => { const e = of(id, 'event'); return e && kindOf.get(e.broker) === 'queue' ? [event(id, e)] : [] }),
  ]

  // ---- APIs and stores ----
  const apis = base.apis.flatMap(a => {
    const id = apiId(a.service)
    if (clean[id] === null) return []
    const e = of(id, 'api')
    return [{ ...a, id, ...(e ? { endpoints: e.endpoints } : {}) }]
  })
  for (const id of added) {
    const e = of(id, 'api')
    if (e && ids.has(e.service) && !apis.some(a => a.service === e.service)) apis.push({ id, service: e.service, context: 'Added', endpoints: e.endpoints, callers: [] })
  }
  const stores = [
    ...base.stores.flatMap(s => {
      const id = storeId(s.store, s.title)
      if (clean[id] === null) return []
      const e = of(id, 'store')
      return [{ ...s, id, ...(e ? { title: e.title, rows: e.rows } : {}) }]
    }),
    ...added.flatMap(id => { const e = of(id, 'store'); return e && ids.has(e.store) ? [{ id, store: e.store, kind: e.type, title: e.title, rows: e.rows }] : [] }),
  ]
  const entries = Object.entries(clean)
  const board: BoardInfo = {
    hidden: entries.filter(([, c]) => c === null).map(([id]) => id),
    frames: Object.fromEntries(entries.flatMap(([id, c]) => (c?.kind === 'frame' ? [[id, { title: c.title, why: c.why }]] : []))),
    notes: entries.flatMap(([id, c]) => (c?.kind === 'note' && id.startsWith('new:') ? [{ id, title: c.title, text: c.text }] : [])),
  }
  const whys = Object.fromEntries(entries.flatMap(([id, c]) => (c?.kind === 'why' && c.text && id.startsWith('why:') ? [[id.slice(4), c.text]] : [])))
  return { ...base, tables, relations, events, apis, stores, engines, board, whys }
}

/** The editable content of a box, as it is now. */
export function contentOf(id: string, schema: SchemaModel): Content | null {
  const t = schema.tables.find(x => x.id === id)
  if (t) return { kind: 'table', name: t.name, context: t.context, owner: t.owner, store: t.store, columns: t.columns.map(({ name, native, pk, unique, nullable, indexed, ref, options }) => ({ name, native, pk, unique, nullable, indexed, ...(ref ? { ref } : {}), ...(options ? { options } : {}) })) }
  const e = schema.events.find(x => x.id === id)
  if (e) return { kind: 'event', name: e.name, topic: e.topic, key: e.key, broker: e.broker, producers: e.producers, consumers: e.consumers, fields: e.fields.slice(5).map(({ name, native, nullable }) => ({ name, native, nullable })) }
  const a = schema.apis.find(x => x.id === id)
  if (a) return { kind: 'api', service: a.service, endpoints: a.endpoints }
  const s = schema.stores.find(x => x.id === id)
  if (s) return { kind: 'store', store: s.store, type: s.kind, title: s.title, rows: s.rows }
  const n = schema.board?.notes.find(x => x.id === id)
  return n ? { kind: 'note', title: n.title, text: n.text } : null
}

/** An event's sender and receiver chips are edited through the event they belong to. */
export function chipOf(id: string): { event: string; side: 'producers' | 'consumers'; node: string } | null {
  const m = /^(.*):(from|to):([^:]+)$/.exec(id)
  return m ? { event: m[1], side: m[2] === 'from' ? 'producers' : 'consumers', node: m[3] } : null
}

export type AddKind = 'workflow' | 'lld' | 'table' | 'event' | 'api' | 'store' | 'note'
/** A new box with sensible contents, or the reason it cannot be added yet. */
export function newContent(kind: AddKind, nodes: DiagramNode[], schema: SchemaModel): Content | string {
  const of = (...k: string[]) => nodes.filter(n => k.includes(shapeOf(n)))
  const service = of('vm', 'worker')[0] ?? nodes[0]
  switch (kind) {
    case 'workflow': return {
      kind,
      flowId: 'auth',
      label: 'New Step',
      subtitle: 'Describe user or system action',
      nodeKind: 'action',
      notes: '',
      branches: [],
    }
    case 'lld': return {
      kind,
      name: 'CustomService',
      stereotype: 'service',
      pattern: 'Strategy + Repository',
      module: 'domain',
      notes: 'Single-responsibility domain service orchestrating business rules.',
      attributes: [{ visibility: '-', name: 'repository', type: 'IRepository' }],
      methods: [{ visibility: '+', signature: 'execute(cmd: Command)', returnType: 'Result' }],
    }
    case 'table': {
      const store = Object.keys(schema.engines)[0]
      if (!store || !service) return 'Add a database component to the diagram first; a table needs a place to live.'
      const sample = schema.tables.find(t => t.store === store)
      const native = (type: string, fallback: string) => schema.tables.filter(t => t.store === store).flatMap(t => t.columns).find(c => c.type === type && !c.options)?.native ?? fallback
      return { kind, name: 'new_table', context: sample?.context ?? 'General', owner: sample?.owner ?? service.id, store, columns: [{ name: 'id', native: native('id', 'uuid'), pk: true, unique: false, nullable: false, indexed: false }, { name: 'name', native: native('str', 'varchar(255)'), pk: false, unique: false, nullable: false, indexed: false }] }
    }
    case 'event': {
      const broker = of('queue')[0]
      if (!broker) return 'Add a queue or Kafka component to the diagram first; events travel through it.'
      return { kind, name: 'NewEvent', topic: 'new-event.v1', key: 'entity_id', broker: broker.id, producers: service ? [service.id] : [], consumers: [], fields: [{ name: 'entity_id', native: 'uuid', nullable: false }] }
    }
    case 'api': {
      const free = of('vm', 'worker', 'gateway', 'asset').find(n => !schema.apis.some(a => a.service === n.id))
      if (!free) return 'Every service already has an API box. Add endpoints to an existing one, or add a service first.'
      return { kind, service: free.id, endpoints: [{ method: 'GET', path: '/v1/items', request: 'cursor, limit', response: 'items, next_cursor' }] }
    }
    case 'store': {
      const n = of('cache', 'bucket', 'warehouse')[0] ?? of('database').find(x => !engineOf(x))
      if (!n) return 'Add a cache, file storage, search or analytics component to the diagram first.'
      const type = shapeOf(n) === 'cache' ? 'cache' : shapeOf(n) === 'bucket' ? 'files' : shapeOf(n) === 'warehouse' ? 'warehouse' : 'index'
      return { kind, store: n.id, type, title: 'New item', rows: [['key:{id}', 'What it holds', 'How long it is kept']] }
    }
    default: return { kind: 'note', title: 'Note', text: 'Write your note here.' }
  }
}

export const edgeKey = (e: DiagramEdge, i: number) => e.id ?? `e${i}`

/** Apply user edits (updates, deletions, hand-added classes) onto a derived LLD model. */
export function applyLldEdits(base: LldModel, edits: Edits): LldModel {
  const clean = cleanEdits(edits)
  const classes: LldClass[] = base.classes.flatMap(cls => {
    if (clean[cls.id] === null) return []
    const e = clean[cls.id]
    if (e?.kind !== 'lld') return [cls]
    return [{
      ...cls,
      name: e.name,
      stereotype: e.stereotype,
      pattern: e.pattern,
      module: e.module,
      notes: e.notes,
      attributes: e.attributes,
      methods: e.methods,
    }]
  })
  for (const [id, c] of Object.entries(clean)) {
    if (!id.startsWith('new:') || c?.kind !== 'lld') continue
    classes.push({
      id,
      name: c.name,
      stereotype: c.stereotype,
      pattern: c.pattern,
      module: c.module,
      notes: c.notes,
      attributes: c.attributes,
      methods: c.methods,
      proposed: true,
    })
  }
  const active = new Set(classes.map(c => c.id))
  const relations = base.relations.filter(rel => active.has(rel.from) && active.has(rel.to))
  return { ...base, classes, relations }
}

export function lldContentOf(id: string, lld: LldModel): Content | null {
  const c = lld.classes.find(x => x.id === id)
  return c ? {
    kind: 'lld',
    name: c.name,
    stereotype: c.stereotype,
    pattern: c.pattern,
    module: c.module,
    notes: c.notes,
    attributes: c.attributes,
    methods: c.methods,
  } : null
}

/** Apply user edits (rename, change shape/subtitle/notes, edit branches, add/delete steps) to a WorkflowModel. */
export function applyWorkflowEdits(base: WorkflowModel, edits: Edits): WorkflowModel {
  const clean = cleanEdits(edits)
  const flowIds = new Set(base.flows.map(f => f.id))
  const flows = base.flows.map(flow => {
    const editedNodes: WorkflowNode[] = flow.nodes.flatMap(node => {
      if (clean[node.id] === null) return []
      const e = clean[node.id]
      if (e?.kind !== 'workflow') return [node]
      return [{
        ...node,
        label: e.label,
        subtitle: e.subtitle || undefined,
        kind: e.nodeKind,
        notes: e.notes || undefined,
      }]
    })

    for (const [id, c] of Object.entries(clean)) {
      if (!id.startsWith('new:') || c?.kind !== 'workflow') continue
      const targetFlowId = flowIds.has(c.flowId) ? c.flowId : base.flows[0]?.id
      if (targetFlowId !== flow.id) continue
      editedNodes.push({
        id,
        flowId: flow.id,
        label: c.label,
        subtitle: c.subtitle || undefined,
        kind: c.nodeKind,
        notes: c.notes || undefined,
        proposed: true,
      })
    }

    const activeIds = new Set(editedNodes.map(n => n.id))
    // Keep edges whose source was NOT replaced by a workflow edit (and both endpoints still exist).
    const keptEdges: WorkflowEdge[] = flow.edges.filter(edge => {
      if (!activeIds.has(edge.from) || !activeIds.has(edge.to)) return false
      const srcEdit = clean[edge.from]
      return !(srcEdit && srcEdit.kind === 'workflow')
    })

    // Append edited/new outgoing branches for every edited or newly added node in this flow.
    for (const node of editedNodes) {
      const e = clean[node.id]
      if (!e || e.kind !== 'workflow') continue
      e.branches.forEach((b, idx) => {
        if (!activeIds.has(b.to) || b.to === node.id) return
        keptEdges.push({
          id: b.id || `wfe:${flow.id}:${node.id}-${b.to}-${idx}`,
          flowId: flow.id,
          from: node.id,
          to: b.to,
          ...(b.label ? { label: b.label } : {}),
          style: b.style,
        })
      })
    }

    return { ...flow, nodes: editedNodes, edges: keptEdges }
  })

  return { flows }
}

export function workflowContentOf(id: string, model: WorkflowModel): Content | null {
  for (const flow of model.flows) {
    const n = flow.nodes.find(x => x.id === id)
    if (!n) continue
    const branches = flow.edges
      .filter(e => e.from === id)
      .map(e => ({ id: e.id, to: e.to, label: e.label ?? '', style: e.style }))
    return {
      kind: 'workflow',
      flowId: flow.id,
      label: n.label,
      subtitle: n.subtitle ?? '',
      nodeKind: n.kind,
      notes: n.notes ?? '',
      branches,
    }
  }
  return null
}
