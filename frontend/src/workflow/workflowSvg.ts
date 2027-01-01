// Renders end-to-end App Logic Workflow flowcharts in the clean editorial style
// of the reference diagram: bold title, dark rounded screen pills, diamond decision
// nodes, light-gray action/system cards, crisp orthogonal arrows, and capsule end pill.
import type { ElkExtendedEdge, ElkNode } from 'elkjs/lib/elk-api'
import { getElk, type Box, type Point } from '../diagram/layout.ts'
import { esc } from '../diagram/shapes.ts'
import { crossings, pathWithHops } from '../diagram/svg.ts'
import { wrapText } from '../diagram/model.ts'
import { fit, INK, MUTED, sheet, type SheetMeta } from '../schema/schemaSvg.ts'
import type { WorkflowEdge, WorkflowFlow, WorkflowNode } from './workflowModel.ts'

const FONT = 'Inter, Roboto, Helvetica, Arial, sans-serif'
const DARK_FILL = '#111318'
const STEP_FILL = '#e2e5e9'
const STEP_BORDER = '#cbd2d9'
const DECISION_FILL = '#dcdfe4'
const DECISION_BORDER = '#b0b7c0'
const SYSTEM_FILL = '#eef1f5'
const SYSTEM_BORDER = '#64748b'
const ARROW_COLOR = '#374151'

export interface WorkflowLayout {
  width: number
  height: number
  boxes: (Box & { node: WorkflowNode })[]
  edges: { id: string; source: string; target: string; points: Point[]; edge: WorkflowEdge }[]
}

const splitLines = (text: string, maxChars: number, maxLines = 4): string[] =>
  text
    .split('\n')
    .flatMap(raw => wrapText(raw.trim(), maxChars, maxLines))
    .slice(0, maxLines)

export function workflowBoxSize(node: WorkflowNode): { width: number; height: number } {
  if (node.kind === 'decision') {
    const titleLines = splitLines(node.label, 18, 3)
    const longest = Math.max(8, ...titleLines.map(l => l.length))
    // Diamonds need generous horizontal/vertical room so centered text never clips edges.
    const width = Math.min(250, Math.max(158, Math.ceil(longest * 8.4 + 68)))
    const height = Math.min(148, Math.max(88, titleLines.length * 18 + 52))
    return { width, height }
  }

  const titleLines = splitLines(node.label, 28, 3)
  const subLines = node.subtitle ? splitLines(node.subtitle, 32, 6) : []
  const maxLen = Math.max(
    14,
    ...titleLines.map(l => l.length),
    ...subLines.map(l => Math.ceil(l.length * 0.85)),
  )

  if (node.kind === 'screen' || node.kind === 'terminal') {
    const width = Math.min(280, Math.max(176, Math.ceil(maxLen * 7.8 + 44)))
    const height = Math.max(46, titleLines.length * 18 + 24)
    return { width, height }
  }

  const width = Math.min(270, Math.max(166, Math.ceil(maxLen * 7.2 + 30)))
  const tagSpace = node.kind === 'system' ? 14 : 0
  const height = Math.max(44, tagSpace + titleLines.length * 16 + subLines.length * 13 + (subLines.length ? 22 : 18))
  return { width, height }
}

export function workflowBoxSvg(b: Box, node: WorkflowNode): string {
  const cx = b.x + b.width / 2
  const cy = b.y + b.height / 2

  if (node.kind === 'decision') {
    const lines = splitLines(node.label, 18, 3)
    const topY = cy - ((lines.length - 1) * 16) / 2 + 4
    const pts = `${cx},${b.y} ${b.x + b.width},${cy} ${cx},${b.y + b.height} ${b.x},${cy}`
    return `<polygon points="${pts}" fill="${DECISION_FILL}" stroke="${DECISION_BORDER}" stroke-width="1.2"/>`
      + lines.map((l, i) => `<text x="${cx}" y="${topY + i * 16}" text-anchor="middle" font-size="12" font-weight="700" fill="${INK}">${esc(l)}</text>`).join('')
  }

  if (node.kind === 'screen' || node.kind === 'terminal') {
    const rx = node.kind === 'terminal' ? Math.round(b.height / 2) : 6
    const lines = splitLines(node.label, 28, 3)
    const topY = cy - ((lines.length - 1) * 17) / 2 + 4.5
    return `<rect x="${b.x}" y="${b.y}" width="${b.width}" height="${b.height}" rx="${rx}" fill="${DARK_FILL}"/>`
      + lines.map((l, i) => `<text x="${cx}" y="${topY + i * 17}" text-anchor="middle" font-size="13" font-weight="700" fill="#ffffff">${esc(l)}</text>`).join('')
  }

  const isSystem = node.kind === 'system'
  const fill = isSystem ? SYSTEM_FILL : STEP_FILL
  const border = isSystem ? SYSTEM_BORDER : STEP_BORDER
  const dash = isSystem ? ' stroke-dasharray="4 2"' : ''
  const titleLines = splitLines(node.label, 28, 3)
  const subLines = node.subtitle ? splitLines(node.subtitle, 32, 6) : []
  const tagH = isSystem ? 14 : 0
  const blockH = tagH + titleLines.length * 16 + subLines.length * 13 + (subLines.length ? 6 : 0)
  let y = cy - blockH / 2 + 12

  let svg = `<rect x="${b.x}" y="${b.y}" width="${b.width}" height="${b.height}" rx="2" fill="${fill}" stroke="${border}" stroke-width="1.15"${dash}/>`
  if (isSystem) {
    svg += `<text x="${cx}" y="${y}" text-anchor="middle" font-size="8.5" font-weight="700" letter-spacing="0.8" fill="#475569">SYSTEM</text>`
    y += 14
  }
  titleLines.forEach(l => {
    svg += `<text x="${cx}" y="${y}" text-anchor="middle" font-size="11.5" font-weight="700" fill="${INK}">${esc(l)}</text>`
    y += 16
  })
  if (subLines.length) {
    y += 3
    subLines.forEach(l => {
      svg += `<text x="${cx}" y="${y}" text-anchor="middle" font-size="9.5" fill="#334155">${esc(l)}</text>`
      y += 13
    })
  }
  return svg
}

export const WORKFLOW_DEFS = `<defs>
  <marker id="wf-arrow" viewBox="0 0 10 10" refX="9.2" refY="5" markerWidth="8" markerHeight="8" markerUnits="userSpaceOnUse" orient="auto">
    <path d="M0 1.2L9.5 5L0 8.8z" fill="${ARROW_COLOR}"/>
  </marker>
</defs>`

export async function layoutWorkflow(flow: WorkflowFlow): Promise<WorkflowLayout> {
  if (!flow.nodes.length) {
    return { width: 0, height: 0, boxes: [], edges: [] }
  }
  const byId = new Map(flow.nodes.map(n => [n.id, n]))
  const validEdges = flow.edges.filter(e => byId.has(e.from) && byId.has(e.to) && e.from !== e.to)

  const BACK_LABELS = /^(from verification link|redirect|retry|re-upload|back|update cart|fix & retry|cancel|later)$/i
  const isBackEdge = (e: WorkflowEdge) => Boolean(e.label && BACK_LABELS.test(e.label.trim()))
  const entryId = flow.nodes.find(n => !validEdges.some(e => !isBackEdge(e) && e.to === n.id))?.id
  const topTargets = new Set(validEdges.filter(e => e.from === entryId && !isBackEdge(e)).map(e => e.to))

  const graph: ElkNode = await (await getElk()).layout<ElkNode>({
    id: `wf-root-${flow.id}`,
    layoutOptions: {
      'elk.algorithm': 'layered',
      'elk.direction': 'DOWN',
      'elk.edgeRouting': 'ORTHOGONAL',
      'elk.layered.nodePlacement.strategy': 'NETWORK_SIMPLEX',
      'elk.layered.crossingMinimization.strategy': 'LAYER_SWEEP',
      'elk.layered.considerModelOrder.strategy': 'NODES_AND_EDGES',
      'elk.layered.cycleBreaking.strategy': 'MODEL_ORDER',
      'elk.layered.thoroughness': '40',
      'elk.spacing.nodeNode': '32',
      'elk.spacing.edgeEdge': '14',
      'elk.spacing.edgeNode': '24',
      'elk.layered.spacing.nodeNodeBetweenLayers': '46',
      'elk.layered.spacing.edgeNodeBetweenLayers': '24',
      'elk.layered.spacing.edgeEdgeBetweenLayers': '14',
      'elk.aspectRatio': '0.95',
    },
    children: flow.nodes.map(n => ({
      id: n.id,
      ...workflowBoxSize(n),
      layoutOptions: {
        ...(n.id === entryId ? { 'elk.layered.layering.layerConstraint': 'FIRST' } : {}),
        ...(n.kind === 'terminal' ? { 'elk.layered.layering.layerConstraint': 'LAST' } : {}),
      },
    })),
    edges: validEdges.map((e, i): ElkExtendedEdge => ({
      id: e.id || `wfe-${i}`,
      sources: [e.from],
      targets: [e.to],
      ...(isBackEdge(e)
        ? { layoutOptions: { 'elk.layered.priority.direction': '0' } }
        : topTargets.has(e.to) && e.from === entryId
          ? { layoutOptions: { 'elk.layered.priority.shortness': '10' } }
          : {}),
    })),
  })

  const dx = 44
  const dy = 76
  const boxes: WorkflowLayout['boxes'] = (graph.children ?? []).map(c => ({
    x: Math.round((c.x ?? 0) + dx),
    y: Math.round((c.y ?? 0) + dy),
    width: Math.round(c.width ?? 180),
    height: Math.round(c.height ?? 50),
    node: byId.get(c.id)!,
  }))
  const edges: WorkflowLayout['edges'] = (graph.edges ?? []).map((e: ElkExtendedEdge, i) => {
    const s = e.sections?.[0]
    const points = s
      ? [s.startPoint, ...(s.bendPoints ?? []), s.endPoint].map(p => ({
          x: Math.round((p.x + dx) * 10) / 10,
          y: Math.round((p.y + dy) * 10) / 10,
        }))
      : []
    return {
      id: e.id,
      source: validEdges[i].from,
      target: validEdges[i].to,
      points,
      edge: validEdges[i],
    }
  })
  return {
    width: Math.max(760, Math.ceil((graph.width ?? 600) + dx * 2)),
    height: Math.ceil((graph.height ?? 400) + dy + 44),
    boxes,
    edges,
  }
}

function labelAnchor(points: Point[]): Point {
  if (points.length === 2) {
    return { x: (points[0].x + points[1].x) / 2, y: (points[0].y + points[1].y) / 2 }
  }
  // Pick the longest segment so labels sit cleanly on a straight run.
  let best = { a: points[0], b: points[1], len: -1 }
  for (let i = 1; i < points.length; i++) {
    const a = points[i - 1]
    const b = points[i]
    const len = Math.hypot(b.x - a.x, b.y - a.y)
    if (len > best.len) best = { a, b, len }
  }
  return { x: (best.a.x + best.b.x) / 2, y: (best.a.y + best.b.y) / 2 }
}

export function workflowEdgesSvg(edges: WorkflowLayout['edges']): string {
  const hops = crossings(edges)
  return edges
    .filter(e => e.points.length >= 2)
    .map(e => {
      const d = pathWithHops(e.points, hops.get(e.id) ?? [])
      const dashed = e.edge.style === 'dashed'
      let label = ''
      if (e.edge.label) {
        const pt = labelAnchor(e.points)
        const text = fit(e.edge.label, 28)
        const w = Math.max(28, Math.round(text.length * 6.3 + 12))
        label = `<rect x="${pt.x - w / 2}" y="${pt.y - 9}" width="${w}" height="17" rx="3" fill="#f4f5f7" fill-opacity=".95"/>`
          + `<text x="${pt.x}" y="${pt.y + 3}" text-anchor="middle" font-size="10.5" font-weight="600" fill="${INK}">${esc(text)}</text>`
      }
      return `<g data-edge="${esc(e.id)}" data-s="${esc(e.source)}" data-t="${esc(e.target)}">`
        + `<path d="${d}" fill="none" stroke="${ARROW_COLOR}" stroke-width="1.35" stroke-linejoin="round"${dashed ? ' stroke-dasharray="5 3"' : ''} marker-end="url(#wf-arrow)"/>`
        + `<path d="${d}" fill="none" stroke="transparent" stroke-width="10" pointer-events="stroke"/>`
        + `${label}<title>${esc(e.edge.label || `${e.source} → ${e.target}`)}</title></g>`
    })
    .join('')
}

export async function renderWorkflowDiagram(flow: WorkflowFlow, meta: SheetMeta): Promise<string> {
  if (!flow.nodes.length) {
    return sheet(980, 220, `<text x="48" y="110" font-size="14" fill="${MUTED}">Add workflow steps to design the end-to-end app logic flow.</text>`, 'App logic workflow', meta)
  }
  const l = await layoutWorkflow(flow)
  const heading = `<text x="${l.width / 2}" y="52" text-anchor="middle" font-family="${FONT}" font-size="30" font-weight="800" letter-spacing="-0.6" fill="${DARK_FILL}">${esc(flow.title)}</text>`
  const bg = `<rect x="13" y="13" width="${Math.max(l.width, 980) - 26}" height="${l.height - 13}" fill="#f4f5f7"/>`
  const offsetX = Math.max(0, (980 - l.width) / 2)
  const body =
    bg +
    `<g transform="translate(${offsetX} 0)">` +
    WORKFLOW_DEFS +
    heading +
    workflowEdgesSvg(l.edges) +
    l.boxes
      .map(
        b =>
          `<g data-node="${esc(b.node.id)}">${workflowBoxSvg(b, b.node)}<title>${esc(`${b.node.label.replace(/\n/g, ' ')} (${b.node.kind})${b.node.notes ? ` — ${b.node.notes}` : ''}`)}</title></g>`,
      )
      .join('') +
    `</g>`

  const legend = [
    'Dark rounded box: Screen / Page  ·  Diamond: Decision branch (Yes / No)  ·  Gray box: User / App step  ·  Dashed box: System / Async event  ·  Black pill: End screen',
    flow.description,
  ]
  return sheet(l.width, l.height, body, 'App logic workflow', meta, legend)
}
