// Edits the text of one schema box. Changes apply shortly after typing stops, and when a field or the panel closes.
import { Plus, Trash2, X } from 'lucide-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { nodeName, shapeOf, type DiagramNode } from '../diagram/model.ts'
import type { LldStereotype } from '../lld/lldModel.ts'
import type { WorkflowEdgeStyle, WorkflowFlow, WorkflowNodeKind } from '../workflow/workflowModel.ts'
import { isType, METHODS, type Content } from '../schema/edits.ts'

const LLD_STEREOTYPES: LldStereotype[] = ['service', 'controller', 'interface', 'strategy', 'repository', 'entity', 'enum']
const LLD_VIS: ('+' | '-' | '#')[] = ['-', '+', '#']
const WF_NODE_KINDS: { value: WorkflowNodeKind; label: string }[] = [
  { value: 'screen', label: 'Screen / Page (dark box)' },
  { value: 'decision', label: 'Decision (diamond)' },
  { value: 'action', label: 'Action / Step (gray box)' },
  { value: 'system', label: 'System / Async (dashed box)' },
  { value: 'terminal', label: 'End Screen (black pill)' },
]

export type ConnectionRow = { id: string; number: number; title: string; carries: string; why: string }
type Props = {
  id?: string; title: string; content: Content | null; rows?: ConnectionRow[]; nodes: DiagramNode[]; tables: string[]; workflows?: WorkflowFlow[]
  edited: boolean; focus: string; costBox?: boolean
  onChange: (c: Content) => void; onDelete: () => void; onReset?: () => void; onClose: () => void
  onConnection: (id: string, change: { carries?: string; why?: string }) => void; onDeleteConnection: (id: string) => void
}

/** Reports after a short pause, so the board does not jump on every key and nothing typed is ever lost. */
function Text({ value, onCommit, label, area, invalid }: { value: string; onCommit: (v: string) => void; label: string; area?: boolean; invalid?: (v: string) => string }) {
  const [draft, setDraft] = useState(value)
  const live = useRef({ draft, value, commit: () => undefined as void })
  // Text stored with its spaces tidied must not pull the cursor back while someone is typing.
  useEffect(() => { if (live.current.draft.trim() !== value.trim()) setDraft(value) }, [value])
  const problem = invalid?.(draft) ?? ''
  const commit = () => { if (draft.trim() !== value.trim() && !problem) onCommit(draft) }
  live.current = { draft, value, commit }
  useEffect(() => { const timer = window.setTimeout(() => live.current.commit(), 350); return () => window.clearTimeout(timer) }, [draft])
  useEffect(() => () => live.current.commit(), [])
  const common = { value: draft, 'aria-label': label, 'data-value': value, 'aria-invalid': !!problem, title: problem || label, placeholder: label, onBlur: () => { commit(); if (problem) setDraft(value) } }
  return area
    ? <textarea {...common} rows={3} onChange={e => setDraft(e.target.value)} />
    : <input {...common} onChange={e => setDraft(e.target.value)} onKeyDown={e => { if (e.key === 'Enter' || ((e.ctrlKey || e.metaKey) && e.key === 's')) commit(); if (e.key === 'Enter') e.currentTarget.blur(); if (e.key === 'Escape') setDraft(value) }} />
}
const Flag = ({ on, label, hint, onToggle }: { on: boolean; label: string; hint: string; onToggle: () => void }) =>
  <button type="button" className={`box-flag${on ? ' on' : ''}`} aria-pressed={on} title={hint} onClick={onToggle}>{label}</button>
const Remove = ({ what, onClick }: { what: string; onClick: () => void }) => <button type="button" className="box-remove" title={`Delete ${what}`} aria-label={`Delete ${what}`} onClick={onClick}><Trash2 size={13} /></button>
const Add = ({ children, onClick }: { children: ReactNode; onClick: () => void }) => <button type="button" className="button button-secondary button-small box-add" onClick={onClick}><Plus size={13} /> {children}</button>
const Pick = ({ label, value, options, onPick }: { label: string; value: string; options: DiagramNode[]; onPick: (id: string) => void }) =>
  <label className="box-field"><span>{label}</span><select value={value} onChange={e => onPick(e.target.value)}>{options.map(n => <option key={n.id} value={n.id}>{nodeName(n)}</option>)}</select></label>

const replace = <T,>(list: T[], i: number, change: Partial<T>) => list.map((x, k) => (k === i ? { ...x, ...change } : x))
const without = <T,>(list: T[], i: number) => list.filter((_, k) => k !== i)
const fresh = (names: string[], base: string) => { let n = base; for (let i = 2; names.includes(n); i++) n = `${base}_${i}`; return n }

export function BoxEditor({ id, title, content: c, rows, nodes, tables, workflows = [], edited, focus, costBox, onChange, onDelete, onReset, onClose, onConnection, onDeleteConnection }: Props) {
  const root = useRef<HTMLElement>(null)
  // Double-clicking text on the board opens the field that holds it.
  useEffect(() => {
    if (!focus) return
    const fields = [...(root.current?.querySelectorAll<HTMLInputElement>('input,textarea') ?? [])]
    const text = focus.replace(/…$/, '').split('\n')[0].trim()
    const hit = text && (fields.find(f => f.dataset.value === text) ?? fields.find(f => f.dataset.value && (f.dataset.value.startsWith(text) || text.includes(f.dataset.value))))
    ;(hit || fields[0])?.focus()
    if (hit) hit.select()
  }, [focus])

  const required = (what: string) => (v: string) => v.trim() ? '' : `${what} cannot be empty`
  const named = (list: { name: string }[], i: number) => (v: string) => !v.trim() ? 'A name is needed' : list.some((x, k) => k !== i && x.name === v.trim()) ? 'That name is already used here' : ''
  const typed = (v: string) => isType(v.trim()) ? '' : 'Use a type such as text, integer or varchar(255)'
  const of = (...k: string[]) => nodes.filter(n => k.includes(shapeOf(n)))

  return <aside ref={root} className="inspector box-editor" aria-label="Edit box">
    <div className="inspector-heading"><div><span className="eyebrow-small">BOX</span><h3 title={title}>{title}</h3></div><button className="icon-button" title="Close" onClick={onClose}><X size={15} /></button></div>
    <div className="box-body">
      {c?.kind === 'table' && <>
        <label className="box-field"><span>Table name</span><Text label="Table name" value={c.name} invalid={v => required('The name')(v) || (v.trim() !== c.name && tables.includes(v.trim()) ? 'Another table has this name' : '')} onCommit={v => onChange({ ...c, name: v.trim() })} /></label>
        <label className="box-field"><span>Group</span><Text label="Group" value={c.context} invalid={required('The group')} onCommit={v => onChange({ ...c, context: v.trim() })} /></label>
        <Pick label="Owned by" value={c.owner} options={of('vm', 'worker', 'asset', 'gateway')} onPick={owner => onChange({ ...c, owner })} />
        <h4>Columns</h4>
        {c.columns.map((k, i) => <div className="box-row" key={i}>
          <div className="box-line"><Text label="Column name" value={k.name} invalid={named(c.columns, i)} onCommit={v => onChange({ ...c, columns: replace(c.columns, i, { name: v.trim() }) })} /><Remove what={`column ${k.name}`} onClick={() => onChange({ ...c, columns: without(c.columns, i) })} /></div>
          <div className="box-line"><Text label="Type" value={k.native} invalid={typed} onCommit={v => onChange({ ...c, columns: replace(c.columns, i, { native: v.trim() }) })} />
            <Flag label="PK" hint="Primary key" on={k.pk} onToggle={() => onChange({ ...c, columns: replace(c.columns, i, { pk: !k.pk, nullable: false }) })} />
            <Flag label="UQ" hint="Unique" on={k.unique} onToggle={() => onChange({ ...c, columns: replace(c.columns, i, { unique: !k.unique }) })} />
            <Flag label="IX" hint="Indexed" on={k.indexed} onToggle={() => onChange({ ...c, columns: replace(c.columns, i, { indexed: !k.indexed }) })} />
            <Flag label="?" hint="May be empty" on={k.nullable} onToggle={() => onChange({ ...c, columns: replace(c.columns, i, { nullable: !k.nullable && !k.pk }) })} /></div>
          <label className="box-ref"><span>Refers to</span><select aria-label={`${k.name} refers to`} value={k.ref ?? ''} onChange={e => onChange({ ...c, columns: replace(c.columns, i, { ref: e.target.value || undefined }) })}><option value="">nothing</option>{tables.map(t => <option key={t}>{t}</option>)}</select></label>
          {k.options && <label className="box-ref"><span>Allowed</span><Text label="Allowed values" value={k.options.join(', ')} onCommit={v => { const o = v.split(',').map(x => x.trim()).filter(Boolean); onChange({ ...c, columns: replace(c.columns, i, { options: o.length ? o : undefined }) }) }} /></label>}
        </div>)}
        <Add onClick={() => onChange({ ...c, columns: [...c.columns, { name: fresh(c.columns.map(x => x.name), 'new_column'), native: 'text', pk: false, unique: false, nullable: true, indexed: false }] })}>Add column</Add>
      </>}
      {c?.kind === 'event' && <>
        <label className="box-field"><span>Event name</span><Text label="Event name" value={c.name} invalid={required('The name')} onCommit={v => onChange({ ...c, name: v.trim() })} /></label>
        <label className="box-field"><span>Topic</span><Text label="Topic" value={c.topic} onCommit={v => onChange({ ...c, topic: v.trim() })} /></label>
        <label className="box-field"><span>Partition key</span><select value={c.key} onChange={e => onChange({ ...c, key: e.target.value })}>{[...new Set([c.key, ...c.fields.map(f => f.name)])].map(f => <option key={f}>{f}</option>)}</select></label>
        <h4>Fields</h4>
        {c.fields.map((f, i) => <div className="box-row" key={i}><div className="box-line"><Text label="Field name" value={f.name} invalid={named(c.fields, i)} onCommit={v => onChange({ ...c, fields: replace(c.fields, i, { name: v.trim() }), key: c.key === f.name ? v.trim() : c.key })} /><Remove what={`field ${f.name}`} onClick={() => onChange({ ...c, fields: without(c.fields, i) })} /></div>
          <div className="box-line"><Text label="Type" value={f.native} invalid={typed} onCommit={v => onChange({ ...c, fields: replace(c.fields, i, { native: v.trim() }) })} /><Flag label="?" hint="May be empty" on={f.nullable} onToggle={() => onChange({ ...c, fields: replace(c.fields, i, { nullable: !f.nullable }) })} /></div></div>)}
        <Add onClick={() => onChange({ ...c, fields: [...c.fields, { name: fresh(c.fields.map(x => x.name), 'new_field'), native: 'string', nullable: false }] })}>Add field</Add>
        {(['producers', 'consumers'] as const).map(side => <div key={side}><h4>{side === 'producers' ? 'Sent by' : 'Received by'}</h4>
          {c[side].map((id, i) => <div className="box-line" key={id}><span className="box-name">{nodes.find(n => n.id === id) ? nodeName(nodes.find(n => n.id === id)!) : id}</span><Remove what="this component" onClick={() => onChange({ ...c, [side]: without(c[side], i) })} /></div>)}
          <select className="box-more" aria-label={`Add to ${side}`} value="" onChange={e => { if (e.target.value) onChange({ ...c, [side]: [...c[side], e.target.value] }) }}><option value="">Add a component…</option>{nodes.filter(n => !c[side].includes(n.id) && n.id !== c.broker).map(n => <option key={n.id} value={n.id}>{nodeName(n)}</option>)}</select></div>)}
      </>}
      {c?.kind === 'api' && <><h4>Endpoints</h4>
        {c.endpoints.map((e, i) => <div className="box-row" key={i}>
          <div className="box-line"><select aria-label="Method" className="box-method" value={e.method} onChange={x => onChange({ ...c, endpoints: replace(c.endpoints, i, { method: x.target.value }) })}>{METHODS.map(m => <option key={m}>{m}</option>)}</select><Text label="Path" value={e.path} invalid={v => v.trim().startsWith('/') ? '' : 'A path starts with /'} onCommit={v => onChange({ ...c, endpoints: replace(c.endpoints, i, { path: v.trim() }) })} /><Remove what={`endpoint ${e.path}`} onClick={() => onChange({ ...c, endpoints: without(c.endpoints, i) })} /></div>
          <Text label="Request fields" value={e.request === '-' ? '' : e.request} onCommit={v => onChange({ ...c, endpoints: replace(c.endpoints, i, { request: v.trim() || '-' }) })} />
          <Text label="Response fields" value={e.response} onCommit={v => onChange({ ...c, endpoints: replace(c.endpoints, i, { response: v.trim() || '204 No Content' }) })} /></div>)}
        <Add onClick={() => onChange({ ...c, endpoints: [...c.endpoints, { method: 'GET', path: '/v1/new', request: '-', response: 'item' }] })}>Add endpoint</Add></>}
      {c?.kind === 'store' && <>
        <label className="box-field"><span>Title</span><Text label="Title" value={c.title} invalid={required('The title')} onCommit={v => onChange({ ...c, title: v.trim() })} /></label>
        <h4>Rows</h4>
        {c.rows.map((r, i) => <div className="box-row" key={i}><div className="box-line"><Text label="Name" value={r[0]} invalid={required('The name')} onCommit={v => onChange({ ...c, rows: c.rows.map((x, k) => k === i ? [v.trim(), x[1], x[2]] : x) })} /><Remove what={`row ${r[0]}`} onClick={() => onChange({ ...c, rows: without(c.rows, i) })} /></div>
          <Text label="Content or type" value={r[1]} onCommit={v => onChange({ ...c, rows: c.rows.map((x, k) => k === i ? [x[0], v.trim(), x[2]] : x) })} /><Text label="Rule or remark" value={r[2]} onCommit={v => onChange({ ...c, rows: c.rows.map((x, k) => k === i ? [x[0], x[1], v.trim()] : x) })} /></div>)}
        <Add onClick={() => onChange({ ...c, rows: [...c.rows, ['new_item', '', '']] })}>Add row</Add></>}
      {c?.kind === 'lld' && <>
        <label className="box-field"><span>Class / Interface name</span><Text label="Class name" value={c.name} invalid={required('Class name')} onCommit={v => onChange({ ...c, name: v.trim() })} /></label>
        <label className="box-field"><span>Stereotype</span><select value={c.stereotype} onChange={e => onChange({ ...c, stereotype: e.target.value as LldStereotype })}>{LLD_STEREOTYPES.map(s => <option key={s} value={s}>{s}</option>)}</select></label>
        <label className="box-field"><span>Design pattern</span><Text label="Design pattern" value={c.pattern} onCommit={v => onChange({ ...c, pattern: v.trim() })} /></label>
        <label className="box-field"><span>Module</span><Text label="Module" value={c.module} onCommit={v => onChange({ ...c, module: v.trim() })} /></label>
        <label className="box-field"><span>Concurrency &amp; SOLID notes</span><Text area label="Notes" value={c.notes} onCommit={v => onChange({ ...c, notes: v })} /></label>
        <h4>Attributes</h4>
        {c.attributes.map((a, i) => <div className="box-row" key={i}>
          <div className="box-line">
            <select aria-label="Visibility" className="box-method" value={a.visibility} onChange={e => onChange({ ...c, attributes: replace(c.attributes, i, { visibility: e.target.value as '+' | '-' | '#' }) })}>{LLD_VIS.map(v => <option key={v} value={v}>{v}</option>)}</select>
            <Text label="Attribute name" value={a.name} invalid={required('Attribute name')} onCommit={v => onChange({ ...c, attributes: replace(c.attributes, i, { name: v.trim() }) })} />
            <Remove what={`attribute ${a.name}`} onClick={() => onChange({ ...c, attributes: without(c.attributes, i) })} />
          </div>
          <Text label="Type" value={a.type} onCommit={v => onChange({ ...c, attributes: replace(c.attributes, i, { type: v.trim() || 'string' }) })} />
        </div>)}
        <Add onClick={() => onChange({ ...c, attributes: [...c.attributes, { visibility: '-', name: fresh(c.attributes.map(x => x.name), 'field'), type: 'string' }] })}>Add attribute</Add>
        {c.stereotype !== 'enum' && <>
          <h4>Methods</h4>
          {c.methods.map((m, i) => <div className="box-row" key={i}>
            <div className="box-line">
              <select aria-label="Visibility" className="box-method" value={m.visibility} onChange={e => onChange({ ...c, methods: replace(c.methods, i, { visibility: e.target.value as '+' | '-' | '#' }) })}>{LLD_VIS.map(v => <option key={v} value={v}>{v}</option>)}</select>
              <Text label="Signature" value={m.signature} invalid={required('Signature')} onCommit={v => onChange({ ...c, methods: replace(c.methods, i, { signature: v.trim() }) })} />
              <Remove what={`method ${m.signature}`} onClick={() => onChange({ ...c, methods: without(c.methods, i) })} />
            </div>
            <Text label="Return type" value={m.returnType} onCommit={v => onChange({ ...c, methods: replace(c.methods, i, { returnType: v.trim() || 'void' }) })} />
          </div>)}
          <Add onClick={() => onChange({ ...c, methods: [...c.methods, { visibility: '+', signature: 'handle(cmd: Command)', returnType: 'Result' }] })}>Add method</Add>
        </>}
      </>}
      {c?.kind === 'workflow' && (() => {
        const flow = workflows.find(f => f.id === c.flowId) ?? workflows[0]
        const targets = flow ? flow.nodes.filter(n => n.id !== id) : []
        const allTargets = flow ? flow.nodes.filter(n => n.id !== id) : []
        return <>
          {workflows.length > 1 && (
            <label className="box-field">
              <span>Workflow</span>
              <select value={flow?.id ?? c.flowId} onChange={e => onChange({ ...c, flowId: e.target.value, branches: [] })}>
                {workflows.map(f => <option key={f.id} value={f.id}>{f.title}</option>)}
              </select>
            </label>
          )}
          <label className="box-field">
            <span>Step shape</span>
            <select value={c.nodeKind} onChange={e => onChange({ ...c, nodeKind: e.target.value as WorkflowNodeKind })}>
              {WF_NODE_KINDS.map(k => <option key={k.value} value={k.value}>{k.label}</option>)}
            </select>
          </label>
          <label className="box-field"><span>Label</span><Text area label="Step label" value={c.label} invalid={required('The label')} onCommit={v => onChange({ ...c, label: v.trim() })} /></label>
          <label className="box-field"><span>Details / Subtitle</span><Text area label="Details or form fields" value={c.subtitle} onCommit={v => onChange({ ...c, subtitle: v.trim() })} /></label>
          <label className="box-field"><span>Notes</span><Text area label="Behavior & edge-case notes" value={c.notes} onCommit={v => onChange({ ...c, notes: v })} /></label>
          <h4>Outgoing branches ({c.branches.length})</h4>
          {c.branches.map((b, i) => (
            <div className="box-row" key={b.id || i}>
              <div className="box-line">
                <select aria-label="Target step" value={b.to} onChange={e => onChange({ ...c, branches: replace(c.branches, i, { to: e.target.value }) })}>
                  {allTargets.map(t => <option key={t.id} value={t.id}>{t.label.replace(/\n/g, ' ')}</option>)}
                </select>
                <Remove what="branch" onClick={() => onChange({ ...c, branches: without(c.branches, i) })} />
              </div>
              <div className="box-line">
                <Text label="Branch label (e.g. Yes, No)" value={b.label} onCommit={v => onChange({ ...c, branches: replace(c.branches, i, { label: v.trim() }) })} />
                <select aria-label="Arrow style" className="box-method" value={b.style} onChange={e => onChange({ ...c, branches: replace(c.branches, i, { style: e.target.value as WorkflowEdgeStyle }) })}>
                  <option value="solid">Solid</option>
                  <option value="dashed">Dashed</option>
                </select>
              </div>
            </div>
          ))}
          {targets.length > 0 && (
            <Add onClick={() => onChange({
              ...c,
              branches: [
                ...c.branches,
                { id: `wfe:${flow?.id ?? c.flowId}:${Date.now()}-${c.branches.length}`, to: targets[0].id, label: c.nodeKind === 'decision' ? 'Yes' : '', style: 'solid' },
              ],
            })}>Add branch</Add>
          )}
        </>
      })()}
      {c?.kind === 'note' && <><label className="box-field"><span>Title</span><Text label="Title" value={c.title} invalid={required('The title')} onCommit={v => onChange({ ...c, title: v.trim() })} /></label><label className="box-field"><span>Text</span><Text area label="Text" value={c.text} onCommit={v => onChange({ ...c, text: v })} /></label></>}
      {c?.kind === 'frame' && <><label className="box-field"><span>Title</span><Text label="Title" value={c.title} invalid={required('The title')} onCommit={v => onChange({ ...c, title: v.trim() })} /></label><label className="box-field"><span>Why it’s here</span><Text area label="Why it is here" value={c.why} onCommit={v => onChange({ ...c, why: v.trim() })} /></label></>}
      {rows?.map(r => <div className="box-row" key={r.id}><div className="box-line"><span className="box-name"><b>{r.number}.</b> {r.title}</span><Remove what={`connection ${r.number} and its arrow`} onClick={() => onDeleteConnection(r.id)} /></div>
        <Text label="What it carries" value={r.carries} invalid={required('This')} onCommit={v => onConnection(r.id, { carries: v.trim() })} /><Text area label="Why it is there" value={r.why} invalid={required('This')} onCommit={v => onConnection(r.id, { why: v.trim() })} /></div>)}
      {!c && !rows && costBox && <p className="box-hint">These amounts are calculated from official prices, so they are not typed in. Use Cost in the top bar to change the users, region, provider or currency. You can move or delete this box.</p>}
      {!c && !rows && !costBox && <p className="box-hint">This box lists the sheets below. Edit a sheet’s title or reason by clicking the sheet’s heading.</p>}
    </div>
    <div className="box-actions">{edited && onReset && <button className="button button-secondary button-small" onClick={onReset}>Restore original</button>}<button className="delete-component" onClick={onDelete}><Trash2 size={14} /> Delete box</button></div>
  </aside>
}
