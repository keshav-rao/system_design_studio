import { ArrowRight, Plus, RotateCcw, Trash2 } from 'lucide-react'
import { useMemo, useState } from 'react'
import type { DiagramEdge, DiagramNode } from '../diagram/model.ts'
import { fileSlug } from '../diagram/svg.ts'
import { SvgPanel } from '../diagram/SvgPanel.tsx'
import { useDrawing } from '../diagram/useDrawing.ts'
import { applyWorkflowEdits, workflowContentOf, type Content, type Edits, type WorkflowBranch } from '../schema/edits.ts'
import type { SchemaModel } from '../schema/schemaModel.ts'
import {
  buildWorkflowModel,
  type WorkflowEdgeStyle,
  type WorkflowNodeKind,
} from './workflowModel.ts'
import { renderWorkflowDiagram } from './workflowSvg.ts'

type Props = {
  title: string
  version: number
  nodes: DiagramNode[]
  edges: DiagramEdge[]
  schema: SchemaModel
  edits: Edits
  onEdit: (id: string, content: Content | null) => void
  onResetId: (id: string) => void
  onResetAll: () => void
  onOpenCanvas?: () => void
}

const KIND_LABELS: Record<WorkflowNodeKind, string> = {
  screen: 'Screen',
  decision: 'Decision',
  action: 'Step',
  system: 'System',
  terminal: 'End Screen',
}

const KIND_OPTIONS: { value: WorkflowNodeKind; label: string }[] = [
  { value: 'screen', label: 'Screen / Page (dark box)' },
  { value: 'decision', label: 'Decision (diamond)' },
  { value: 'action', label: 'Action / Step (gray box)' },
  { value: 'system', label: 'System / Async (dashed box)' },
  { value: 'terminal', label: 'End Screen (black pill)' },
]

export function WorkflowView({
  title,
  version,
  nodes,
  edges,
  schema,
  edits,
  onEdit,
  onResetId,
  onResetAll,
  onOpenCanvas,
}: Props) {
  const baseModel = useMemo(
    () => buildWorkflowModel(nodes, edges, schema, { context: title }),
    [nodes, edges, schema, title],
  )
  const model = useMemo(() => applyWorkflowEdits(baseModel, edits), [baseModel, edits])

  const [pickedFlowId, setPickedFlowId] = useState('')
  const [pickedNodeId, setPickedNodeId] = useState<string | null>(null)
  const [kindFilter, setKindFilter] = useState<'all' | WorkflowNodeKind>('all')

  const flow = model.flows.find(f => f.id === pickedFlowId) ?? (model.flows.length > 1 ? model.flows[1] : model.flows[0])
  const { svg, error } = useDrawing(
    () => (flow ? renderWorkflowDiagram(flow, { title, version }) : Promise.resolve('')),
    [flow, title, version],
  )

  const selectedNode = flow?.nodes.find(n => n.id === pickedNodeId) ?? null
  const selectedContent = useMemo(() => {
    if (!selectedNode) return null
    const c = workflowContentOf(selectedNode.id, model)
    return c && c.kind === 'workflow' ? c : null
  }, [selectedNode, model])

  const editedCount = useMemo(
    () =>
      Object.entries(edits).filter(
        ([id, c]) => id.startsWith('wf:') || (c !== null && c.kind === 'workflow'),
      ).length,
    [edits],
  )

  const outgoingFor = (nodeId: string) =>
    (flow?.edges ?? []).filter(e => e.from === nodeId)

  const nameOf = (nodeId: string) =>
    flow?.nodes.find(n => n.id === nodeId)?.label.replace(/\n/g, ' ') ?? nodeId

  const handleSelectSvg = (pick: { node?: string; edge?: string } | null) => {
    if (!pick) {
      setPickedNodeId(null)
      return
    }
    if (pick.node) {
      setPickedNodeId(pick.node)
      return
    }
    if (pick.edge && flow) {
      const edge = flow.edges.find(e => e.id === pick.edge)
      if (edge) setPickedNodeId(edge.from)
    }
  }

  const handleAddStep = () => {
    if (!flow) return
    const id = `new:${crypto.randomUUID().slice(0, 8)}`
    onEdit(id, {
      kind: 'workflow',
      flowId: flow.id,
      label: 'New Step',
      subtitle: 'Describe user or system action',
      nodeKind: 'action',
      notes: '',
      branches: [],
    })
    setPickedNodeId(id)
  }

  const updateSelected = (patch: Partial<Extract<Content, { kind: 'workflow' }>>) => {
    if (!selectedNode || !selectedContent) return
    onEdit(selectedNode.id, { ...selectedContent, ...patch })
  }

  const updateBranch = (idx: number, patch: Partial<WorkflowBranch>) => {
    if (!selectedContent) return
    const next = selectedContent.branches.map((b, i) => (i === idx ? { ...b, ...patch } : b))
    updateSelected({ branches: next })
  }

  const addBranch = () => {
    if (!selectedNode || !selectedContent || !flow) return
    const target = flow.nodes.find(n => n.id !== selectedNode.id)
    if (!target) return
    const next: WorkflowBranch[] = [
      ...selectedContent.branches,
      {
        id: `wfe:${flow.id}:${Date.now()}-${selectedContent.branches.length}`,
        to: target.id,
        label: selectedContent.nodeKind === 'decision' ? 'Yes' : '',
        style: 'solid',
      },
    ]
    updateSelected({ branches: next })
  }

  const removeBranch = (idx: number) => {
    if (!selectedContent) return
    updateSelected({ branches: selectedContent.branches.filter((_, i) => i !== idx) })
  }

  const handleDeleteNode = () => {
    if (!selectedNode) return
    onEdit(selectedNode.id, null)
    setPickedNodeId(null)
  }

  const filteredNodes = useMemo(
    () =>
      (flow?.nodes ?? []).filter(n => kindFilter === 'all' || n.kind === kindFilter),
    [flow, kindFilter],
  )

  return (
    <section className="result-panel wf-view">
      <div className="wf-header">
        <div>
          <div className="section-kicker">END-TO-END APP LOGIC WORKFLOW</div>
          <h2>{flow?.title ?? 'App logic workflow'}</h2>
          <p className="result-muted">
            {flow?.description ??
              'Screens, decision branches, validation checks, async system events, and recovery paths derived from your architecture.'}{' '}
            Click any component below to edit it here, or open the Canvas to drag and arrange everything visually.
          </p>
        </div>
        <div className="wf-header-actions">
          <button className="button button-secondary button-small" onClick={handleAddStep}>
            <Plus size={14} /> Add step
          </button>
          {editedCount > 0 && (
            <button
              className="button button-secondary button-small"
              onClick={() => {
                setPickedNodeId(null)
                onResetAll()
              }}
            >
              <RotateCcw size={14} /> Restore defaults ({editedCount})
            </button>
          )}
          {onOpenCanvas && (
            <button className="button button-primary button-small" onClick={onOpenCanvas}>
              Edit on canvas <ArrowRight size={14} />
            </button>
          )}
        </div>
      </div>

      {model.flows.length > 1 && (
        <div className="sheet-tabs" role="tablist">
          {model.flows.map(f => (
            <button
              key={f.id}
              role="tab"
              aria-selected={f === flow}
              className={f === flow ? 'active' : ''}
              onClick={() => {
                setPickedFlowId(f.id)
                setPickedNodeId(null)
              }}
            >
              {f.title} <small>{f.nodes.length}</small>
            </button>
          ))}
        </div>
      )}

      {flow && (
        <SvgPanel
          svg={svg}
          error={error}
          name={`${fileSlug(title)}-${flow.id}-workflow`}
          onSelect={handleSelectSvg}
        />
      )}

      {!selectedNode && (
        <p className="result-muted schema-hint">
          Click any screen, diamond decision, step, or arrow in the diagram above to edit its label, shape, notes, or outgoing branches. Changes sync with the editable Canvas.
        </p>
      )}

      {selectedNode && selectedContent && flow && (
        <article className="contract-panel wf-editor-panel">
          <header>
            <div>
              <span className={`wf-badge wf-badge-${selectedNode.kind}`}>
                {KIND_LABELS[selectedNode.kind]}
              </span>
              <h3>{selectedNode.label.replace(/\n/g, ' ')}</h3>
              <p>Changes update the flowchart immediately and carry over to the Canvas.</p>
            </div>
            <div className="wf-editor-head-actions">
              {selectedNode.id in edits && !selectedNode.id.startsWith('new:') && (
                <button
                  className="button button-secondary button-small"
                  onClick={() => onResetId(selectedNode.id)}
                >
                  <RotateCcw size={13} /> Reset step
                </button>
              )}
              <button className="button button-secondary button-small" onClick={handleDeleteNode}>
                <Trash2 size={13} /> Delete step
              </button>
              <button
                className="button button-secondary button-small"
                onClick={() => setPickedNodeId(null)}
              >
                Close
              </button>
            </div>
          </header>

          <div className="wf-editor-grid">
            <label className="wf-field">
              <span>Step shape</span>
              <select
                value={selectedContent.nodeKind}
                onChange={e => updateSelected({ nodeKind: e.target.value as WorkflowNodeKind })}
              >
                {KIND_OPTIONS.map(opt => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </label>
            <label className="wf-field">
              <span>Label (use new lines to wrap)</span>
              <textarea
                rows={2}
                value={selectedContent.label}
                onChange={e => updateSelected({ label: e.target.value })}
              />
            </label>
            <label className="wf-field">
              <span>Details / form fields / subtitle</span>
              <textarea
                rows={2}
                value={selectedContent.subtitle}
                placeholder="Optional fields, validation rules, or payload summary…"
                onChange={e => updateSelected({ subtitle: e.target.value })}
              />
            </label>
            <label className="wf-field">
              <span>Behavior &amp; edge-case notes</span>
              <textarea
                rows={2}
                value={selectedContent.notes}
                placeholder="Describe error handling, security rules, or async behavior…"
                onChange={e => updateSelected({ notes: e.target.value })}
              />
            </label>
          </div>

          <div className="wf-branches">
            <div className="wf-branches-head">
              <b>Outgoing branches ({selectedContent.branches.length})</b>
              <button
                className="button button-secondary button-small"
                disabled={flow.nodes.length < 2}
                onClick={addBranch}
              >
                <Plus size={13} /> Add branch
              </button>
            </div>
            {selectedContent.branches.length === 0 ? (
              <p className="wf-empty-branches">No outgoing arrows yet.</p>
            ) : (
              <div className="wf-branch-list">
                {selectedContent.branches.map((branch, idx) => (
                  <div className="wf-branch-row" key={branch.id || idx}>
                    <select
                      aria-label="Target step"
                      value={branch.to}
                      onChange={e => updateBranch(idx, { to: e.target.value })}
                    >
                      {flow.nodes
                        .filter(n => n.id !== selectedNode.id)
                        .map(n => (
                          <option key={n.id} value={n.id}>
                            → {n.label.replace(/\n/g, ' ')}
                          </option>
                        ))}
                    </select>
                    <input
                      aria-label="Branch label"
                      value={branch.label}
                      placeholder="Label (e.g. Yes, No, Redirect)"
                      onChange={e => updateBranch(idx, { label: e.target.value })}
                    />
                    <select
                      aria-label="Arrow style"
                      value={branch.style}
                      onChange={e =>
                        updateBranch(idx, { style: e.target.value as WorkflowEdgeStyle })
                      }
                    >
                      <option value="solid">Solid arrow</option>
                      <option value="dashed">Dashed (async)</option>
                    </select>
                    <button
                      type="button"
                      className="wf-icon-del"
                      title="Remove branch"
                      aria-label="Remove branch"
                      onClick={() => removeBranch(idx)}
                    >
                      <Trash2 size={14} />
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>
        </article>
      )}

      {flow && (
        <div className="wf-table-section">
          <div className="lld-table-head">
            <h3>
              Workflow steps ({filteredNodes.length} / {flow.nodes.length})
            </h3>
            <div className="sheet-tabs">
              {(['all', 'screen', 'decision', 'action', 'system', 'terminal'] as const).map(k => {
                const count =
                  k === 'all'
                    ? flow.nodes.length
                    : flow.nodes.filter(n => n.kind === k).length
                if (k !== 'all' && count === 0) return null
                return (
                  <button
                    key={k}
                    className={kindFilter === k ? 'active' : ''}
                    onClick={() => setKindFilter(k)}
                  >
                    {k === 'all' ? 'All' : KIND_LABELS[k]} <small>({count})</small>
                  </button>
                )
              })}
            </div>
          </div>

          <details open className="connection-register contract-table">
            <summary>Step-by-step logic &amp; branch inventory</summary>
            <div className="contract-scroll">
              <table>
                <thead>
                  <tr>
                    <th>Step</th>
                    <th>Type</th>
                    <th>Details</th>
                    <th>Outgoing branches</th>
                    <th>Notes</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredNodes.map(node => {
                    const out = outgoingFor(node.id)
                    return (
                      <tr
                        key={node.id}
                        className={pickedNodeId === node.id ? 'wf-row-selected' : undefined}
                      >
                        <td>
                          <button
                            className="text-action"
                            onClick={() => setPickedNodeId(node.id)}
                          >
                            {node.label.replace(/\n/g, ' ')}
                          </button>
                        </td>
                        <td>
                          <span className={`wf-badge wf-badge-${node.kind}`}>
                            {KIND_LABELS[node.kind]}
                          </span>
                        </td>
                        <td>{node.subtitle?.replace(/\n/g, ' ') || '—'}</td>
                        <td>
                          {out.length ? (
                            <ul className="lld-cell-list">
                              {out.map(edge => (
                                <li key={edge.id}>
                                  {edge.label ? <b>[{edge.label}] </b> : null}
                                  → {nameOf(edge.to)}
                                  {edge.style === 'dashed' ? ' (async)' : ''}
                                </li>
                              ))}
                            </ul>
                          ) : (
                            <span className="result-muted">End</span>
                          )}
                        </td>
                        <td>{node.notes || '—'}</td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          </details>
        </div>
      )}
    </section>
  )
}
