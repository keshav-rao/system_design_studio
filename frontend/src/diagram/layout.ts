// Automatic layout: ELK "layered" places components inside fixed swimlanes and
// routes every connection on its own orthogonal path with room for its label.
import type { ELK, ElkExtendedEdge, ElkNode } from 'elkjs/lib/elk-api'
import {
  edgeText, flowOf, isAsync, LANES, laneOf, nodeName, protocolTag, readsFromStorage, shapeOf, wrapText,
  type DiagramEdge, type DiagramNode, type Flow, type ShapeKind,
} from './model.ts'
import { nodeSize, outlineInset } from './shapes.ts'

export type Point = { x: number; y: number }
export interface Box { x: number; y: number; width: number; height: number }
export interface PlacedNode extends Box { node: DiagramNode; kind: ShapeKind; lane: number }
export interface RoutedEdge {
  id: string
  source: string
  target: string
  points: Point[]
  async: boolean
  flow: Flow
  /** The label's first line is the connection number and protocol. */
  numbers: number[]
  bidirectional: boolean
  label: (Box & { lines: string[] }) | null
  title: string
}
export interface DiagramLayout {
  width: number
  height: number
  nodes: PlacedNode[]
  edges: RoutedEdge[]
  lanes: (Box & { title: string })[]
  platform: Box | null
  /** Connections stated as text in a cross-cutting band instead of drawn as arrows. */
  bandEdgeIds: string[]
}

const TOP = 108
const MARGIN = 36
const LABEL_FONT_WIDTH = 5.3
const LABEL_LINE = 12

let engine: Promise<ELK> | null = null
export const getElk = () => (engine ??= import('elkjs/lib/elk.bundled.js').then(m => new m.default() as ELK))

export const edgeId = (e: DiagramEdge, i: number) => e.id ?? `e${i}`

/** mergePairs: draw A→B and B→A as one two-way arrow carrying both labels. */
export async function layoutDiagram(
  allNodes: DiagramNode[], allEdges: DiagramEdge[], { mergePairs = true } = {},
): Promise<DiagramLayout> {
  const byId = new Map(allNodes.map(n => [n.id, n]))
  const kinds = new Map(allNodes.map(n => [n.id, shapeOf(n)]))
  const isBand = (id: string) => kinds.get(id) === 'band'
  const bandEdgeIds: string[] = []

  type Draft = { id: string; source: string; target: string; texts: string[]; async: boolean; two: boolean; title: string; flow: Flow; numbers: number[]; protocol: string }
  const drafts: Draft[] = []
  allEdges.forEach((e, i) => {
    const s = byId.get(e.source_id)
    const t = byId.get(e.target_id)
    if (!s || !t || s === t) return
    if (isBand(s.id) || isBand(t.id)) { bandEdgeIds.push(edgeId(e, i)); return }
    const flip = readsFromStorage(e, t)
    const text = edgeText(e, s, t)
    const source = flip ? t.id : s.id
    const target = flip ? s.id : t.id
    const title = `${nodeName(s)} → ${nodeName(t)}: ${text}${e.protocol ? ` (${e.protocol})` : ''}`
    const twin = mergePairs ? drafts.find(d =>
      !d.two && ((d.source === target && d.target === source) || (d.source === source && d.target === target))) : undefined
    if (twin) {
      twin.two = twin.source !== source
      twin.texts.push(text)
      twin.numbers.push(i + 1)
      twin.title += `\n${title}`
      twin.async = twin.async && isAsync(e, s, t)
    } else {
      drafts.push({ id: edgeId(e, i), source, target, texts: [text], async: isAsync(e, s, t), two: false, title, flow: flowOf(e, s, t), numbers: [i + 1], protocol: protocolTag(e) })
    }
  })

  const ports = new Map<string, number>()
  for (const n of allNodes) {
    const lane = laneOf(n)
    let left = 0
    let right = 0
    for (const d of drafts) {
      const other = d.source === n.id ? d.target : d.target === n.id ? d.source : null
      if (other === null) continue
      const otherLane = laneOf(byId.get(other)!)
      if (otherLane < lane || (otherLane === lane && d.target === n.id)) left++
      else right++
    }
    ports.set(n.id, Math.max(left, right))
  }
  const labelLines = new Map(drafts.map(d => [d.id,
    [[d.numbers.join(', '), d.protocol].filter(Boolean).join(' · '), ...d.texts.flatMap((text, i) => wrapText(d.two ? `${i ? '←' : '→'} ${text}` : text, 22, 3))]]))

  // Providers outside the platform sit in a sub-column after the data stores.
  const partition = (n: DiagramNode) => laneOf(n) + (kinds.get(n.id) === 'external' ? 1 : 0)
  const graph: ElkNode = {
    id: 'root',
    layoutOptions: {
      'elk.algorithm': 'layered',
      'elk.direction': 'RIGHT',
      'elk.edgeRouting': 'ORTHOGONAL',
      'elk.partitioning.activate': 'true',
      'elk.layered.mergeEdges': 'false',
      'elk.separateConnectedComponents': 'false',
      'elk.layered.thoroughness': '40',
      'elk.layered.nodePlacement.strategy': 'NETWORK_SIMPLEX',
      'elk.layered.unnecessaryBendpoints': 'false',
      'elk.spacing.nodeNode': '30',
      'elk.spacing.edgeEdge': '11',
      'elk.spacing.edgeNode': '16',
      'elk.spacing.edgeLabel': '2',
      'elk.layered.spacing.edgeEdgeBetweenLayers': '11',
      'elk.layered.spacing.edgeNodeBetweenLayers': '16',
      'elk.layered.spacing.nodeNodeBetweenLayers': '34',
      'elk.padding': '[top=0,left=0,bottom=0,right=0]',
    },
    children: allNodes.filter(n => !isBand(n.id)).map(n => ({
      id: n.id,
      ...nodeSize(kinds.get(n.id)!, ports.get(n.id), n),
      layoutOptions: { 'elk.partitioning.partition': String(partition(n)) },
    })),
    edges: drafts.map(d => {
      const lines = labelLines.get(d.id)!
      return {
        id: d.id, sources: [d.source], targets: [d.target],
        labels: lines.length ? [{
          id: `${d.id}-label`, text: lines.join(' '),
          width: Math.ceil(Math.max(...lines.map(l => l.length)) * LABEL_FONT_WIDTH + 8),
          height: lines.length * LABEL_LINE + 4,
          layoutOptions: { 'elk.edgeLabels.placement': 'CENTER', 'elk.edgeLabels.inline': 'true' },
        }] : [],
      }
    }),
  }
  const placed = await (await getElk()).layout(graph)

  const nodes: PlacedNode[] = (placed.children ?? []).map(c => {
    const node = byId.get(c.id)!
    return { node, kind: kinds.get(c.id)!, lane: laneOf(node), x: c.x! + MARGIN, y: c.y! + TOP, width: c.width!, height: c.height! }
  })
  const nodeAt = new Map(nodes.map(n => [n.node.id, n]))
  const snap = (p: Point, inner: Point, box: PlacedNode): Point => {
    const left = Math.abs(p.x - box.x) < Math.abs(p.x - box.x - box.width)
    if (p.y !== inner.y) return p
    const inset = outlineInset(box.kind, left ? 'left' : 'right', p.y - box.y, box.height)
    return { x: left ? p.x + inset : p.x - inset, y: p.y }
  }
  const edges: RoutedEdge[] = ((placed.edges ?? []) as ElkExtendedEdge[]).map(e => {
    const d = drafts.find(x => x.id === e.id)!
    const section = e.sections![0]
    const points = [section.startPoint, ...(section.bendPoints ?? []), section.endPoint]
      .map(p => ({ x: p.x + MARGIN, y: p.y + TOP }))
    const last = points.length - 1
    points[0] = snap(points[0], points[1], nodeAt.get(d.source)!)
    points[last] = snap(points[last], points[last - 1], nodeAt.get(d.target)!)
    const l = e.labels?.[0]
    return {
      id: d.id, source: d.source, target: d.target, points, async: d.async, flow: d.flow, numbers: d.numbers, bidirectional: d.two, title: d.title,
      label: l ? { x: l.x! + MARGIN, y: l.y! + TOP, width: l.width!, height: l.height!, lines: labelLines.get(d.id)! } : null,
    }
  })

  const xs = [...nodes.map(n => n.x + n.width), ...edges.flatMap(e => e.points.map(p => p.x))]
  const ys = [...nodes.map(n => n.y + n.height), ...edges.flatMap(e => e.points.map(p => p.y))]
  const right = Math.max(MARGIN + 400, ...xs)
  const bottom = Math.max(TOP, ...ys)

  // External providers are outside the platform, so they get their own brace.
  const external = nodes.filter(n => n.kind === 'external')
  const groups = LANES.map((title, i) => ({
    title: i === 4 && external.length ? 'Data Stores' : title as string,
    members: nodes.filter(n => n.lane === i && n.kind !== 'external'),
  }))
  if (external.length) groups.push({ title: 'External', members: external })
  const lanes = groups
    .filter(l => l.members.length)
    .map(({ title, members }) => {
      const x = Math.min(...members.map(m => m.x))
      const y = Math.min(...members.map(m => m.y))
      return {
        title, x, y,
        width: Math.max(...members.map(m => m.x + m.width)) - x,
        height: Math.max(...members.map(m => m.y + m.height)) - y,
      }
    })
  const inside = nodes.filter(n => n.lane > 0 && n.kind !== 'external')
  const px = Math.min(...inside.map(n => n.x)) - 16
  const platform = inside.length ? {
    x: px, y: 26, width: Math.max(...inside.map(n => n.x + n.width)) + 16 - px, height: bottom + 16 - 26,
  } : null

  const bands: PlacedNode[] = allNodes.filter(n => isBand(n.id)).map((n, i) => {
    const linked = [...new Set(allEdges.filter(e => e.source_id === n.id || e.target_id === n.id)
      .map(e => byId.get(e.source_id === n.id ? e.target_id : e.source_id))
      .filter((x): x is DiagramNode => !!x).map(nodeName))]
    return {
      node: { ...n, rationale: linked.length ? `Connected to: ${linked.join(', ')}` : 'Cross-cutting platform concern' },
      kind: 'band' as const, lane: -1,
      x: MARGIN, y: bottom + 36 + i * 58, width: right - MARGIN, height: 46,
    }
  })
  const end = bands.length ? bands[bands.length - 1].y + 46 : bottom + 16
  return { width: right + MARGIN, height: end + 92, nodes: [...nodes, ...bands], edges, lanes, platform, bandEdgeIds }
}
