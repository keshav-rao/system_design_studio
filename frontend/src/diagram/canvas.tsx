// React Flow adapters: the editable canvas uses the same shapes and routes as exports.
import {
  BaseEdge, EdgeLabelRenderer, getSmoothStepPath, Handle, MarkerType, Position, useInternalNode,
  type Edge, type EdgeProps, type Node,
} from '@xyflow/react'
import { createContext, useContext } from 'react'
import { assetUrl, isAsset } from './assets.ts'
import { edgeId, layoutDiagram, type Point } from './layout.ts'
import { flowOf, FLOWS, isAsync, shapeOf, wrapText, type DiagramEdge, type DiagramNode } from './model.ts'
import { iconsFor, iconSvg, techLogo } from './icons.ts'
import { nodeSize, shapeSvg } from './shapes.ts'
import { pathOf } from './svg.ts'
import './diagram.css'

export type SketchData = {
  label: string; slug: string; category: string; description?: string; color: string
  layer?: string; replicas?: number; config?: Record<string, unknown>; size?: { width: number; height: number }; note?: string
}
export type SketchNode = Node<SketchData>
type Route = { points: Point[]; lines: string[]; at: Point; source: Point; target: Point }

export const toDiagramNode = (n: SketchNode): DiagramNode => ({
  id: n.id, slug: n.data.slug, label: n.data.label, category: n.data.category, layer: n.data.layer, replicas: n.data.replicas, config: n.data.config,
})
/** Changes what an arrow says, including the label already laid out on it. */
export const relabel = (e: Edge, label: string): Edge => {
  const route = e.data?.route as { lines: string[] } | undefined
  return { ...e, label, data: { ...e.data, ...(route ? { route: { ...route, lines: [route.lines[0], ...wrapText(label, 22, 3)] } } : {}) } }
}
export const toDiagramEdge = (e: Edge): DiagramEdge => ({
  id: e.id, source_id: e.source, target_id: e.target,
  label: typeof e.label === 'string' ? e.label : null,
  protocol: typeof e.data?.protocol === 'string' ? e.data.protocol : null,
})

/** Raised when shapes change size, so older saved canvases are re-arranged once. */
const LAYOUT_VERSION = 3
export const isArranged = (edges: Edge[]) => edges.some(e => e.data?.arranged === LAYOUT_VERSION)

export const EDGE_STYLE = {
  type: 'routed',
  markerEnd: { type: MarkerType.ArrowClosed, color: '#4b535d', width: 16, height: 16 },
  style: { stroke: '#4b535d', strokeWidth: 1.3 },
}

/** Positions every component and stores each connection's own route on the edge. */
export async function arrange(nodes: SketchNode[], edges: Edge[]): Promise<{ nodes: SketchNode[]; edges: Edge[] }> {
  if (!nodes.length) return { nodes, edges }
  const models = nodes.map(toDiagramNode)
  const links = edges.map(toDiagramEdge)
  const layout = await layoutDiagram(models, links, { mergePairs: false })
  const placed = new Map(layout.nodes.map(n => [n.node.id, n]))
  const routes = new Map(layout.edges.map(e => [e.id, e]))
  const byId = new Map(models.map(m => [m.id, m]))
  return {
    nodes: nodes.map(n => {
      const p = placed.get(n.id)
      if (!p) return n
      const note = p.kind === 'band' ? p.node.rationale ?? undefined : undefined
      return { ...n, position: { x: p.x, y: p.y }, data: { ...n.data, size: { width: p.width, height: p.height }, note } }
    }),
    edges: edges.map((e, i) => {
      const id = edgeId(links[i], i)
      const r = routes.get(id)
      const s = byId.get(e.source)
      const t = byId.get(e.target)
      const a = placed.get(e.source)
      const b = placed.get(e.target)
      const route: Route | undefined = r?.label && a && b ? {
        points: r.points, lines: r.label.lines,
        at: { x: r.label.x + r.label.width / 2, y: r.label.y + r.label.height / 2 },
        source: { x: a.x, y: a.y }, target: { x: b.x, y: b.y },
      } : undefined
      const color = s && t ? FLOWS[flowOf(links[i], s, t)].color : EDGE_STYLE.style.stroke
      const dashed = !!s && !!t && isAsync(links[i], s, t)
      return {
        ...e, ...EDGE_STYLE, animated: false,
        markerEnd: { ...EDGE_STYLE.markerEnd, color },
        style: { ...EDGE_STYLE.style, stroke: color, ...(dashed ? { strokeDasharray: '5 3' } : {}) },
        data: { ...e.data, route, band: layout.bandEdgeIds.includes(id), arranged: LAYOUT_VERSION },
      }
    }),
  }
}

/** What each component costs a month, shown on its box. */
export const CostTags = createContext<Map<string, { text: string; missing: boolean; title: string }>>(new Map())

export function NodeCard({ id, data, selected }: { id: string; data: SketchData; selected: boolean }) {
  const node: DiagramNode = { id, slug: data.slug, label: data.label, category: data.category, layer: data.layer, replicas: data.replicas, config: data.config, rationale: data.note }
  const tag = useContext(CostTags).get(id)
  const kind = shapeOf(node)
  // Sizes can come from an imported file and end up in markup, so only numbers may pass.
  const size = nodeSize(kind, 1, node)
  const width = Number(data.size?.width) || size.width
  const height = Number(data.size?.height) || size.height
  return <div className={`diagram-node ${selected ? 'is-selected' : ''}`} style={{ width, height }} title={data.description}>
    <Handle type="target" position={Position.Left} className="node-handle" />
    <svg width={width} height={height} overflow="visible" dangerouslySetInnerHTML={{ __html: shapeSvg(node, kind, width, height) }} />
    <Handle type="source" position={Position.Right} className="node-handle" />
    {tag && <span className={`cost-tag${tag.missing ? ' is-missing' : ''}`} title={tag.title}>{tag.text}</span>}
  </div>
}

/** Small logo for the component library and the inspector. */
export function ComponentLogo({ slug, label, category, size = 20 }: { slug: string; label: string; category: string; size?: number }) {
  if (isAsset(slug)) return <img src={assetUrl(slug)} alt="" loading="lazy" style={{ maxWidth: size + 8, maxHeight: size + 8 }} />
  const node = { id: slug, slug, label, category }
  const html = iconSvg(techLogo(node) ?? iconsFor(node)[0], size / 2, size / 2, size, size)
  return <svg width={size} height={size} aria-hidden="true" dangerouslySetInnerHTML={{ __html: html }} />
}

const same = (a: Point, b: Point) => Math.abs(a.x - b.x) < 1 && Math.abs(a.y - b.y) < 1

/** Live connection numbers, so labels, the explained list and the diagram always agree. */
export const EdgeNumbers = createContext<Map<string, number>>(new Map())

export function RoutedEdgeView(p: EdgeProps) {
  const number = useContext(EdgeNumbers).get(p.id)
  const source = useInternalNode(p.source)
  const target = useInternalNode(p.target)
  // Telemetry links are listed in the cross-cutting band rather than drawn.
  if (p.data?.band) return null
  const route = p.data?.route as Route | undefined
  // A dragged component invalidates the route; fall back to a live path.
  const fresh = route && source && target && same(source.position, route.source) && same(target.position, route.target)
  const { sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition } = p
  const [live, lx, ly] = getSmoothStepPath({ sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition, borderRadius: 0 })
  const at = fresh ? route.at : { x: lx, y: ly }
  const stored = route?.lines ?? ['', ...(typeof p.label === 'string' ? wrapText(p.label, 22, 3) : [])]
  const lines = number ? [stored[0].replace(/^\d+(, \d+)*/, String(number)) || String(number), ...stored.slice(1)] : stored.filter(Boolean)
  return <>
    <BaseEdge id={p.id} path={fresh ? pathOf(route.points) : live} markerEnd={p.markerEnd} style={p.style} />
    {lines.length > 0 && <EdgeLabelRenderer>
      <div className="diagram-edge-label" style={{ transform: `translate(-50%,-50%) translate(${at.x}px,${at.y}px)` }}>
        {lines.map((l, i) => <span key={i} style={number && i === 0 ? { color: p.style?.stroke, fontWeight: 700, fontSize: 9.5 } : undefined}>{l}</span>)}
      </div>
    </EdgeLabelRenderer>}
  </>
}
