import { useMemo, useState } from 'react'
import { contractsFor } from '../schema/contracts.ts'
import { ContractPanel, NodeSchemaPanel } from '../schema/SchemaPanels.tsx'
import type { SchemaModel } from '../schema/schemaModel.ts'
import { nodeName, type DiagramEdge, type DiagramNode } from './model.ts'
import { fileSlug, renderDiagram } from './svg.ts'
import { SvgPanel } from './SvgPanel.tsx'
import { useDrawing } from './useDrawing.ts'

type Props = { title: string; version: number; nodes: DiagramNode[]; edges: DiagramEdge[]; schema: SchemaModel }

export function ArchitectureDiagram({ title, version, nodes, edges, schema }: Props) {
  const [pick, setPick] = useState<{ node?: string; edge?: string } | null>(null)
  const { svg, error } = useDrawing(() => renderDiagram(title, nodes, edges, version), [title, version, nodes, edges])
  const contracts = useMemo(() => contractsFor(nodes, edges, schema), [nodes, edges, schema])
  const picked = contracts.find(c => c.id === pick?.edge)
  // A two-way arrow stands for every connection between the same two components.
  const shown = picked ? contracts.filter(c => [c.from, c.to].sort().join() === [picked.from, picked.to].sort().join()) : []
  const node = nodes.find(n => n.id === pick?.node)

  return <>
    <SvgPanel svg={svg} error={error} name={`${fileSlug(title)}-architecture`} onSelect={setPick}/>
    {!pick && <p className="result-muted schema-hint">Click an arrow to see its contract, or a component to see its schema.</p>}
    {shown.map(c => <ContractPanel key={c.id} contract={c}/>)}
    {node && <NodeSchemaPanel name={nodeName(node)} id={node.id} schema={schema}/>}
    <details className="connection-register contract-table"><summary>Connection contracts ({contracts.length})</summary>
      <div className="contract-scroll"><table><thead><tr><th>#</th><th>From</th><th>To</th><th>Carries</th><th>Protocol</th><th>Style</th></tr></thead><tbody>
        {contracts.map(c => <tr key={c.id}><td><button className="text-action" onClick={() => setPick({ edge: c.id })}>{c.number}</button></td><td>{c.from}</td><td>{c.to}</td><td>{c.purpose}</td><td>{c.protocol}</td><td>{c.style}</td></tr>)}
      </tbody></table></div>
    </details>
  </>
}
