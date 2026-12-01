import { FLOWS, type Flow } from '../diagram/model.ts'
import type { Contract } from './contracts.ts'
import type { SchemaModel } from './schemaModel.ts'
import './schema.css'

type Group = { title: string; rows: [string, string][] }
const Groups = ({ groups }: { groups: Group[] }) => <div className="schema-groups">{groups.map((g, i) => <div className="schema-group" key={`${g.title}-${i}`}>
  <b>{g.title}</b><dl>{g.rows.map(([a, b], j) => <div key={j}><dt>{a}</dt><dd>{b === '-' ? 'none' : b}</dd></div>)}</dl>
</div>)}</div>

export function ContractPanel({ contract: c }: { contract: Contract }) {
  return <section className="contract-panel" style={{ borderTopColor: FLOWS[c.flow as Flow].color }} aria-live="polite">
    <header><span className="contract-number" style={{ background: FLOWS[c.flow as Flow].color }}>{c.number}</span><div><h3>{c.from} → {c.to}</h3><p>{c.purpose}</p></div><span className="contract-meta">{c.protocol} · {c.style}</span></header>
    <dl className="contract-guarantees">{c.guarantees.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
    {c.payload.length > 0 && <Groups groups={c.payload}/>}
  </section>
}

/** Every schema a component owns, stores, emits or serves. */
export function schemaGroups(id: string, schema: SchemaModel): Group[] {
  return [
    ...schema.tables.filter(t => t.owner === id || t.store === id).map(t => ({ title: `${t.name}${t.proposed ? ' (proposed)' : ''}`, rows: t.columns.map(c => [`${c.name}${c.pk ? '  PK' : c.ref ? '  FK' : ''}`, c.native] as [string, string]) })),
    ...schema.stores.filter(s => s.store === id).map(s => ({ title: s.title, rows: s.rows.map(r => [r[0], r[1]] as [string, string]) })),
    ...schema.apis.filter(a => a.service === id).flatMap(a => a.endpoints.map(e => ({ title: `${e.method} ${e.path}`, rows: [['request', e.request], ['response', e.response]] as [string, string][] }))),
    ...schema.events.filter(e => e.broker === id || e.producers.includes(id) || e.consumers.includes(id)).map(e => ({
      title: `${e.producers.includes(id) ? 'Emits ' : e.consumers.includes(id) ? 'Consumes ' : ''}${e.name}`, rows: e.fields.map(f => [f.name, f.native] as [string, string]),
    })),
  ]
}

export function NodeSchemaPanel({ name, id, schema, compact = false }: { name: string; id: string; schema: SchemaModel; compact?: boolean }) {
  const groups = schemaGroups(id, schema)
  return <section className={compact ? 'node-schema compact' : 'contract-panel node-schema'}>
    {compact ? <span>Schema</span> : <header><div><h3>{name}</h3><p>{groups.length ? 'Tables, keys, APIs and events this component owns or handles.' : 'This component stores and publishes no schema of its own.'}</p></div></header>}
    {groups.length > 0 ? <Groups groups={groups}/> : compact && <p>No schema of its own. Connect it to a store, service or broker.</p>}
  </section>
}
