// SQL for the relational stores in a design.
import { isType } from './edits.ts'
import type { Column, SchemaModel, Table } from './schemaModel.ts'

const ident = (s: string) => s.replace(/[^a-zA-Z0-9_]/g, '_').slice(0, 60) || '_'
const text = (s: string) => s.replace(/'/g, "''")
/** Comments end at a line break, so a name must never contain one. */
const note = (s: string) => s.replace(/[\r\n]+/g, ' ')

function column(c: Column, mysql: boolean, q: (s: string) => string): string {
  // MySQL cannot index an unbounded or over-long key safely; 191 fits every utf8mb4 limit.
  const type = mysql && c.native === 'varchar(255)' && (c.pk || c.unique || c.indexed) ? 'varchar(191)' : c.native
  const check = c.options ? ` CHECK (${q(c.name)} IN (${c.options.map(o => `'${text(o)}'`).join(', ')}))` : ''
  // Types can be typed by hand; anything that is not a plain type never reaches the script.
  const safe = isType(type) ? type : 'text'
  return `  ${q(c.name)} ${safe}${c.nullable ? ' NULL' : ' NOT NULL'}${c.unique && !c.pk ? ' UNIQUE' : ''}${check}`
}

/** Parents first, so every REFERENCES target already exists. */
function ordered(tables: Table[], model: SchemaModel): Table[] {
  const out: Table[] = []
  const visit = (t: Table, path: string[]) => {
    if (out.includes(t) || path.includes(t.name)) return
    for (const r of model.relations) {
      if (r.from !== t.name || !r.enforced || r.to === t.name) continue
      const parent = tables.find(x => x.name === r.to)
      if (parent) visit(parent, [...path, t.name])
    }
    out.push(t)
  }
  tables.forEach(t => visit(t, []))
  return out
}

export function toSql(model: SchemaModel, store: string, title: string): string {
  const engine = model.engines[store]
  if (engine !== 'postgresql' && engine !== 'mysql') return ''
  const mysql = engine === 'mysql'
  const q = (s: string) => (mysql ? `\`${ident(s)}\`` : `"${ident(s)}"`)
  const schema = (ctx: string) => ident(ctx.toLowerCase().replace(/[^a-z0-9]+/g, '_'))
  const full = (t: Table) => `${q(schema(t.context))}.${q(t.name)}`
  const tables = ordered(model.tables.filter(t => t.store === store), model)
  const out = [`-- ${note(title)}`, `-- ${mysql ? 'MySQL 8' : 'PostgreSQL 16'}. One schema per bounded context; no foreign key crosses a context.`, '']
  for (const ctx of new Set(tables.map(t => t.context))) out.push(`CREATE SCHEMA IF NOT EXISTS ${q(schema(ctx))};`)
  for (const t of tables) {
    const rows = t.columns.map(c => column(c, mysql, q))
    if (!rows.length) continue
    if (t.columns.some(c => c.pk)) rows.push(`  PRIMARY KEY (${t.columns.filter(c => c.pk).map(c => q(c.name)).join(', ')})`)
    for (const r of model.relations.filter(x => x.from === t.name && x.enforced)) {
      const target = model.tables.find(x => x.name === r.to)!
      rows.push(`  FOREIGN KEY (${q(r.column)}) REFERENCES ${full(target)} (${q(target.columns.find(c => c.pk)!.name)})`)
    }
    out.push('', t.proposed ? '-- Proposed placeholder: confirm what this service stores.' : `-- ${note(t.context)}`)
    for (const r of model.relations.filter(x => x.from === t.name && !x.enforced)) out.push(`-- ${r.column} refers to ${r.to}, owned by another context (no foreign key).`)
    out.push(`CREATE TABLE ${full(t)} (\n${rows.join(',\n')}\n);`)
    for (const c of t.columns) {
      if (c.indexed && !c.unique) out.push(`CREATE INDEX ${q(`ix_${t.name}_${c.name}`)} ON ${full(t)} (${q(c.name)});`)
    }
  }
  return `${out.join('\n')}\n`
}
