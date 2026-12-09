import { useMemo, useState } from 'react'
import type { DiagramEdge, DiagramNode } from '../diagram/model.ts'
import { fileSlug } from '../diagram/svg.ts'
import { SvgPanel } from '../diagram/SvgPanel.tsx'
import { useDrawing } from '../diagram/useDrawing.ts'
import { applyLldEdits, type Edits } from '../schema/edits.ts'
import type { DomainEntity, SchemaModel } from '../schema/schemaModel.ts'
import { buildLldModel, type LldClass, type LldStereotype } from './lldModel.ts'
import { renderLldDiagram } from './lldSvg.ts'

type Props = {
  title: string
  version: number
  nodes: DiagramNode[]
  edges: DiagramEdge[]
  schema: SchemaModel
  entities?: DomainEntity[]
  edits?: Edits
}

const FILTER_TABS: { id: 'all' | LldStereotype; label: string }[] = [
  { id: 'all', label: 'All' },
  { id: 'controller', label: 'Controllers' },
  { id: 'service', label: 'Services' },
  { id: 'interface', label: 'Interfaces' },
  { id: 'strategy', label: 'Strategies' },
  { id: 'repository', label: 'Repositories' },
  { id: 'entity', label: 'Entities' },
  { id: 'enum', label: 'Enums' },
]

export function LldView({ title, version, nodes, edges, schema, entities = [], edits }: Props) {
  const [pick, setPick] = useState<{ node?: string; edge?: string } | null>(null)
  const [filter, setFilter] = useState<'all' | LldStereotype>('all')

  const lld = useMemo(() => {
    const base = buildLldModel(nodes, edges, schema, { context: title, entities })
    return edits ? applyLldEdits(base, edits) : base
  }, [nodes, edges, schema, title, entities, edits])

  const { svg, error } = useDrawing(
    () => renderLldDiagram(lld, { title, version }),
    [lld, title, version],
  )

  const byId = useMemo(() => new Map(lld.classes.map(c => [c.id, c])), [lld])
  const selectedClass: LldClass | undefined = pick?.node ? byId.get(pick.node) : undefined

  const relationsFor = (clsId: string) =>
    lld.relations
      .filter(r => r.from === clsId || r.to === clsId)
      .map(r => {
        const other = byId.get(r.from === clsId ? r.to : r.from)
        const dir = r.from === clsId ? `→ ${r.kind} →` : `← ${r.kind} ←`
        return `${dir} ${other?.name ?? (r.from === clsId ? r.to : r.from)}${r.label ? ` (${r.label})` : ''}`
      })

  const filteredClasses = useMemo(
    () => (filter === 'all' ? lld.classes : lld.classes.filter(c => c.stereotype === filter)),
    [lld.classes, filter],
  )

  return (
    <section className="result-panel lld-view">
      <h2>Technical LLD</h2>
      <p className="result-muted">
        Object-oriented UML class diagram, interface contracts, design patterns, and SOLID module breakdown derived from the HLD services and data model. Edit classes directly on the Canvas above the HLD diagram.
      </p>

      <SvgPanel svg={svg} error={error} name={`${fileSlug(title)}-lld`} onSelect={setPick} />

      {!pick && (
        <p className="result-muted schema-hint">
          Click any class or interface box above to inspect its full signature, relationships, and SOLID notes.
        </p>
      )}

      {selectedClass && (
        <article className="contract-panel">
          <header>
            <div>
              <h3>
                «{selectedClass.stereotype}» {selectedClass.name}
              </h3>
              <p>
                Pattern: <b>{selectedClass.pattern}</b> · Module: <code>{selectedClass.module}</code>
              </p>
            </div>
            <button className="button button-secondary button-small" onClick={() => setPick(null)}>
              Close
            </button>
          </header>
          <dl className="contract-guarantees">
            <div>
              <dt>Responsibility &amp; Concurrency</dt>
              <dd>{selectedClass.notes || 'Single-responsibility domain unit.'}</dd>
            </div>
            <div>
              <dt>Relationships</dt>
              <dd>{relationsFor(selectedClass.id).join(' · ') || 'Standalone module'}</dd>
            </div>
          </dl>
          <div className="schema-groups">
            <div className="schema-group">
              <b>Attributes ({selectedClass.attributes.length})</b>
              <dl>
                {selectedClass.attributes.length ? (
                  selectedClass.attributes.map((a, i) => (
                    <div key={i}>
                      <dt>{`${a.visibility} ${a.name}`}</dt>
                      <dd>{a.type}</dd>
                    </div>
                  ))
                ) : (
                  <div>
                    <dt>No stored fields</dt>
                    <dd>—</dd>
                  </div>
                )}
              </dl>
            </div>
            <div className="schema-group">
              <b>Methods ({selectedClass.methods.length})</b>
              <dl>
                {selectedClass.methods.length ? (
                  selectedClass.methods.map((m, i) => (
                    <div key={i}>
                      <dt>{`${m.visibility} ${m.signature}`}</dt>
                      <dd>{m.returnType}</dd>
                    </div>
                  ))
                ) : (
                  <div>
                    <dt>Enum / data contract</dt>
                    <dd>—</dd>
                  </div>
                )}
              </dl>
            </div>
          </div>
        </article>
      )}

      {lld.patterns.length > 0 && (
        <div className="lld-section">
          <h3>Design patterns &amp; SOLID architecture</h3>
          <div className="advisor-recs">
            {lld.patterns.map((p, i) => (
              <article className="advisor-rec-card" key={i}>
                <span className="advisor-rec-topic">Design pattern</span>
                <b>{p.name}</b>
                <p>{p.why}</p>
                <small>Applies to: {p.where}</small>
              </article>
            ))}
          </div>
        </div>
      )}

      <div className="lld-section">
        <div className="lld-table-head">
          <h3>Technical LLD Specification Table ({filteredClasses.length} / {lld.classes.length})</h3>
          <div className="sheet-tabs">
            {FILTER_TABS.map(t => {
              const count =
                t.id === 'all'
                  ? lld.classes.length
                  : lld.classes.filter(c => c.stereotype === t.id).length
              if (t.id !== 'all' && count === 0) return null
              return (
                <button
                  key={t.id}
                  className={filter === t.id ? 'active' : ''}
                  onClick={() => setFilter(t.id)}
                >
                  {t.label} <small>({count})</small>
                </button>
              )
            })}
          </div>
        </div>

        <details open className="connection-register contract-table lld-table">
          <summary>Class, interface, method &amp; pattern inventory</summary>
          <div className="contract-scroll">
            <table>
              <thead>
                <tr>
                  <th>Class / Interface</th>
                  <th>Stereotype</th>
                  <th>Pattern &amp; Module</th>
                  <th>Attributes</th>
                  <th>Methods</th>
                  <th>Relationships</th>
                  <th>Concurrency &amp; SOLID Notes</th>
                </tr>
              </thead>
              <tbody>
                {filteredClasses.map(cls => {
                  const rels = relationsFor(cls.id)
                  return (
                    <tr key={cls.id}>
                      <td>
                        <button className="text-action" onClick={() => setPick({ node: cls.id })}>
                          <code>{cls.name}</code>
                        </button>
                      </td>
                      <td>
                        <span className={`lld-badge lld-badge-${cls.stereotype}`}>
                          «{cls.stereotype}»
                        </span>
                      </td>
                      <td>
                        <div>{cls.pattern}</div>
                        <small className="lld-muted-code">{cls.module}</small>
                      </td>
                      <td>
                        {cls.attributes.length ? (
                          <ul className="lld-cell-list">
                            {cls.attributes.map((a, i) => (
                              <li key={i}>
                                <code>{`${a.visibility} ${a.name}: ${a.type}`}</code>
                              </li>
                            ))}
                          </ul>
                        ) : (
                          <span className="result-muted">—</span>
                        )}
                      </td>
                      <td>
                        {cls.methods.length ? (
                          <ul className="lld-cell-list">
                            {cls.methods.map((m, i) => (
                              <li key={i}>
                                <code>{`${m.visibility} ${m.signature}: ${m.returnType}`}</code>
                              </li>
                            ))}
                          </ul>
                        ) : (
                          <span className="result-muted">—</span>
                        )}
                      </td>
                      <td>
                        {rels.length ? (
                          <ul className="lld-cell-list">
                            {rels.map((r, i) => (
                              <li key={i}>{r}</li>
                            ))}
                          </ul>
                        ) : (
                          <span className="result-muted">—</span>
                        )}
                      </td>
                      <td>{cls.notes}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </details>
      </div>
    </section>
  )
}
