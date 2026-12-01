// Turns a design into ordered, checkable build tasks.
import { productOf, hostingOf } from '../diagram/icons.ts'
import { isAsync, nodeName, shapeOf, type DiagramEdge, type DiagramNode } from '../diagram/model.ts'
import type { OperationFlow } from '../schema/flows.ts'
import type { SchemaModel } from '../schema/schemaModel.ts'

export interface Task { id: string; phase: string; title: string; component: string | null; depends_on: string[]; read: string[]; build: string[]; done_when: string[] }

export const techOf = (n: DiagramNode) => [productOf(n) || n.slug, hostingOf(n) && `on ${hostingOf(n)}`].filter(Boolean).join(' ')
export const PHASES = ['Foundation', 'Data stores', 'Messaging', 'Services', 'Workers', 'Edge and clients', 'Operations', 'End-to-end verification'] as const

/** Components in an order where everything a component calls is built before it. */
function inOrder(list: DiagramNode[], nodes: DiagramNode[], edges: DiagramEdge[]): DiagramNode[] {
  const byId = new Map(nodes.map(n => [n.id, n]))
  const out: DiagramNode[] = []
  const visit = (n: DiagramNode, path: Set<string>) => {
    if (out.includes(n) || path.has(n.id)) return
    for (const e of edges) {
      const t = byId.get(e.target_id)
      if (e.source_id === n.id && t && list.includes(t) && !isAsync(e, n, t)) visit(t, new Set([...path, n.id]))
    }
    out.push(n)
  }
  list.forEach(n => visit(n, new Set()))
  return out
}

export function buildTasks(nodes: DiagramNode[], edges: DiagramEdge[], schema: SchemaModel, flows: OperationFlow[]): Task[] {
  const tasks: Task[] = []
  const taskOf = new Map<string, string>()
  const add = (phase: (typeof PHASES)[number], n: DiagramNode | null, t: Omit<Task, 'id' | 'phase' | 'component'>) => {
    const id = `T${String(tasks.length + 1).padStart(2, '0')}`
    tasks.push({ id, phase, component: n?.id ?? null, ...t, depends_on: [...new Set(t.depends_on)] })
    if (n) taskOf.set(n.id, id)
    return id
  }
  const of = (...kinds: string[]) => nodes.filter(n => kinds.includes(shapeOf(n)))
  const near = (n: DiagramNode) => edges.flatMap(e => e.source_id === n.id ? [e.target_id] : []).map(i => taskOf.get(i)).filter((x): x is string => !!x)
  const numbers = (n: DiagramNode, dir: 'source_id' | 'target_id') => edges.flatMap((e, i) => e[dir] === n.id ? [i + 1] : [])

  const base = add('Foundation', null, {
    title: 'Create the repository, shared tooling and local environment', depends_on: [],
    read: ['AGENTS.md', 'spec/architecture.json', 'spec/decisions.md'],
    build: ['Monorepo with one folder per component in `services/`, plus `infra/` and `tests/`', 'Docker Compose file that starts every data store and broker locally', 'Configuration from environment variables, with a committed `.env.example` and no real secrets', 'Formatting, linting, type checks and tests that run with one command', 'Shared library: structured logs, trace_id propagation, problem+json errors, health endpoints'],
    done_when: ['One documented command starts the local environment from a clean checkout', 'One documented command runs all checks and passes'],
  })
  for (const n of of('database', 'cache', 'bucket', 'warehouse')) {
    const engine = schema.engines[n.id]
    const sql = engine === 'postgresql' || engine === 'mysql'
    const cards = schema.stores.filter(s => s.store === n.id)
    add('Data stores', n, {
      title: `Set up ${nodeName(n)} (${techOf(n)})`, depends_on: [base],
      read: [engine ? 'spec/data-model.json' : 'spec/stores.md', ...(sql && schema.tables.some(t => t.store === n.id) ? [`spec/db/${n.id}.sql`] : [])].map(x => x.replace(/[^\w./-]/g, '_')),
      build: engine
        ? [`Migrations for: ${schema.tables.filter(t => t.store === n.id).map(t => t.name).join(', ') || 'no tables yet'}`, 'One least-privilege role per owning service; a service cannot write another service’s tables']
        : cards.map(c => `${c.title}: ${c.rows.map(r => r[0]).join(', ')}`),
      done_when: engine ? ['Migrations apply to an empty database and can be rolled back', 'A test proves a service role cannot write to tables it does not own'] : ['The local instance starts, and a smoke test writes and reads each documented item', 'Expiry, lifecycle and access rules from spec/stores.md are configured'],
    })
  }
  for (const n of of('queue')) {
    const mine = schema.events.filter(e => e.broker === n.id)
    add('Messaging', n, {
      title: `Set up ${nodeName(n)} (${techOf(n)})`, depends_on: [base], read: ['spec/asyncapi.json', 'spec/events/'],
      build: [mine.length ? `Topics: ${mine.map(e => `${e.topic} (key ${e.key})`).join(', ')}` : 'Queue with bounded retries and inspection', 'Producer and consumer helpers that validate messages against spec/events/*.schema.json', 'Consumer deduplication on event_id, bounded retries, then dead letter'],
      done_when: ['A contract test rejects a message that does not match its schema', 'Delivering the same event twice changes state only once'],
    })
  }
  const build = (n: DiagramNode, phase: 'Services' | 'Workers') => {
    const tables = schema.tables.filter(t => t.owner === n.id)
    const api = schema.apis.find(a => a.service === n.id)
    const out = schema.events.filter(e => e.producers.includes(n.id))
    const inn = schema.events.filter(e => e.consumers.includes(n.id))
    const outbox = tables.find(t => t.name.endsWith('_outbox'))
    add(phase, n, {
      title: `Build ${nodeName(n)} (${techOf(n)})`, depends_on: [base, ...near(n)],
      read: ['spec/architecture.json', 'spec/connections.md', ...(api ? ['spec/openapi.json'] : []), ...(out.length + inn.length ? ['spec/asyncapi.json'] : []), ...(tables.length ? ['spec/data-model.json'] : [])],
      build: [
        n.rationale ? `Purpose: ${n.rationale}` : 'Purpose: see spec/architecture.json',
        ...(tables.length ? [`Owns tables: ${tables.map(t => t.name).join(', ')}`] : []),
        ...(api ? [`Serves: ${api.endpoints.map(e => `${e.method} ${e.path}`).join(', ')}`] : []),
        ...(out.length ? [`Publishes: ${out.map(e => e.name).join(', ')}${outbox ? ` through ${outbox.name}, written in the same transaction` : ''}`] : []),
        ...(inn.length ? [`Consumes: ${inn.map(e => e.name).join(', ')}`] : []),
        `Implements connections: outgoing ${numbers(n, 'source_id').join(', ') || 'none'}; incoming ${numbers(n, 'target_id').join(', ') || 'none'}`,
      ],
      done_when: [
        'Unit tests cover its rules, including rejected input',
        ...(api ? ['Contract tests match spec/openapi.json, including unauthenticated and invalid requests'] : []),
        ...(out.length + inn.length ? ['Event contract tests pass; a repeated event has no second effect'] : []),
        ...(tables.length ? ['Integration tests run against the real local database'] : []),
        'Health endpoint, structured logs and trace_id are present',
      ],
    })
  }
  inOrder(of('vm', 'asset'), nodes, edges).forEach(n => build(n, 'Services'))
  inOrder(of('worker'), nodes, edges).forEach(n => build(n, 'Workers'))
  for (const n of [...of('external'), ...of('gateway'), ...of('cdn'), ...of('client')]) {
    const kind = shapeOf(n)
    add('Edge and clients', n, {
      title: `${kind === 'external' ? 'Integrate' : kind === 'client' ? 'Build' : 'Configure'} ${nodeName(n)} (${techOf(n)})`, depends_on: [base, ...near(n)],
      read: ['spec/connections.md', 'spec/openapi.json'],
      build: [n.rationale ?? 'See spec/architecture.json', `Implements connections: outgoing ${numbers(n, 'source_id').join(', ') || 'none'}; incoming ${numbers(n, 'target_id').join(', ') || 'none'}`],
      done_when: kind === 'external' ? ['A local fake stands in for the provider, so tests need no real account', 'Retries and delivery status are handled; credentials come from the environment']
        : kind === 'client' ? ['The main screens work against the local environment', 'Loading, empty, error and signed-out states exist; keyboard use works']
          : ['Every listed route reaches its target in the local environment', 'Authentication, rate limiting and request size limits are tested where they apply'],
    })
  }
  const all = tasks.map(t => t.id)
  add('Operations', of('band')[0] ?? null, {
    title: 'Observability, security review and deployment configuration', depends_on: all, read: ['spec/architecture.json', 'spec/decisions.md'],
    build: ['Dashboards and alerts for errors, latency, queue lag and dead letters', 'Infrastructure as code for the hosting named in spec/architecture.json, reviewed but not applied', 'Backup and restore procedure for every system of record', 'Threat review of every public endpoint'],
    done_when: ['A restore from backup is demonstrated locally', 'No secret appears in the repository or logs', 'A human has been asked before anything is deployed'],
  })
  const before = tasks.map(t => t.id)
  for (const f of flows) add('End-to-end verification', null, {
    title: `Prove the flow: ${f.title}`, depends_on: before, read: ['spec/flows.md', 'diagrams/architecture.svg'],
    build: [`Automated test that performs all ${f.steps.length} steps in order`],
    done_when: ['The test passes against the local environment from a clean start', 'It also passes when any one event is delivered twice', ...(f.steps.some(s => s.number === null) ? ['The missing connection in this flow has been raised with a human'] : [])],
  })
  return tasks
}
