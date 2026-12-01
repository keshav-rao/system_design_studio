import { useMemo, useState } from 'react'
import { nodeName, type DiagramEdge, type DiagramNode } from '../diagram/model.ts'
import { fileSlug } from '../diagram/svg.ts'
import { SvgPanel } from '../diagram/SvgPanel.tsx'
import { useDrawing } from '../diagram/useDrawing.ts'
import { buildFlows } from './flows.ts'
import { renderFlow } from './flowSvg.ts'
import type { SchemaModel } from './schemaModel.ts'
import './schema.css'

type Props = { title: string; version: number; nodes: DiagramNode[]; edges: DiagramEdge[]; schema: SchemaModel }

export function FlowsView({ title, version, nodes, edges, schema }: Props) {
  const flows = useMemo(() => buildFlows(nodes, edges, schema), [nodes, edges, schema])
  const [picked, setPicked] = useState('')
  const flow = flows.find(f => f.id === picked) ?? flows[0]
  const { svg, error } = useDrawing(() => flow ? renderFlow(flow, nodes, { title, version }) : '', [flow, nodes, title, version])
  const name = (id: string) => { const n = nodes.find(x => x.id === id); return n ? nodeName(n) : id }

  return <section className="result-panel">
    <div className="section-kicker">DETAILED DATA FLOW</div><h2>Important system behavior</h2>
    <p className="result-muted">Each step shows who sends, what travels, and who receives, using this design’s actual components and connections. Missing links are drawn in red instead of being implied.</p>
    {!flow ? <p className="result-muted">This design has no connections yet.</p> : <>
      <div className="sheet-tabs" role="tablist">{flows.map(f =>
        <button key={f.id} role="tab" aria-selected={f === flow} className={f === flow ? 'active' : ''} onClick={() => setPicked(f.id)}>{f.title} <small>{f.steps.length}</small></button>)}</div>
      <SvgPanel svg={svg} error={error} name={`${fileSlug(title)}-${flow.id}-flow`}/>
      <details className="connection-register"><summary>Read this flow as text</summary><ol className="flow-text">
        {flow.steps.map((s, i) => <li key={i}>{name(s.from)} → {name(s.to)}: {s.purpose}</li>)}
      </ol></details>
    </>}
  </section>
}
