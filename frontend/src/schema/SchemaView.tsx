import { Download } from 'lucide-react'
import { useMemo, useState } from 'react'
import type { DiagramNode } from '../diagram/model.ts'
import { downloadBlob, fileSlug } from '../diagram/svg.ts'
import { SvgPanel } from '../diagram/SvgPanel.tsx'
import { useDrawing } from '../diagram/useDrawing.ts'
import { toSql } from './ddl.ts'
import type { SchemaModel } from './schemaModel.ts'
import { renderApis, renderErd, renderEvents, renderStores } from './schemaSvg.ts'
import './schema.css'

type Props = { title: string; version: number; nodes: DiagramNode[]; schema: SchemaModel }
const SHEETS = { data: 'Data model', events: 'Event contracts', apis: 'API contracts', stores: 'Caches, files, search' } as const
const DRAW = { data: renderErd, events: renderEvents, apis: renderApis, stores: renderStores }

export function SchemaView({ title, version, nodes, schema }: Props) {
  const [sheet, setSheet] = useState<keyof typeof SHEETS>('data')
  const { svg, error } = useDrawing(() => DRAW[sheet](schema, nodes, { title, version }), [sheet, schema, nodes, title, version])
  const sql = useMemo(() => Object.keys(schema.engines).map(s => toSql(schema, s, title)).filter(Boolean).join('\n'), [schema, title])
  const count = { data: schema.tables.length, events: schema.events.length, apis: schema.apis.reduce((n, a) => n + a.endpoints.length, 0), stores: schema.stores.length }

  return <section className="result-panel">
    <div className="section-kicker">DATA & CONTRACTS</div><h2>Schemas and what travels between components</h2>
    <p className="result-muted">Derived from this version’s services, stores and connections using reference models for each capability. Review names and types with the owning teams; anything the design does not specify is marked proposed.</p>
    <div className="sheet-tabs" role="tablist">{(Object.keys(SHEETS) as (keyof typeof SHEETS)[]).map(k =>
      <button key={k} role="tab" aria-selected={sheet === k} className={sheet === k ? 'active' : ''} onClick={() => setSheet(k)}>{SHEETS[k]} <small>{count[k]}</small></button>)}</div>
    <SvgPanel svg={svg} error={error} name={`${fileSlug(title)}-${sheet}`} actions={sheet === 'data' && sql
      ? <button className="button button-secondary button-small" onClick={() => downloadBlob(new Blob([sql], { type: 'text/plain' }), `${fileSlug(title)}-schema.sql`)}><Download size={14}/> Export SQL</button> : null}/>
  </section>
}
