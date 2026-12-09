// Renders UML Class Diagrams for Low-Level Design (LLD) using ELK layout.
import type { ElkExtendedEdge, ElkNode } from 'elkjs/lib/elk-api'
import { getElk, type Box, type Point } from '../diagram/layout.ts'
import { esc } from '../diagram/shapes.ts'
import { crossings, pathWithHops } from '../diagram/svg.ts'
import { fit, INK, MONO, MUTED, RULE, sheet, t, type SheetMeta } from '../schema/schemaSvg.ts'
import type { LldClass, LldModel, LldRelation, LldStereotype } from './lldModel.ts'

const STEREOTYPE_COLORS: Record<LldStereotype, { header: string; border: string; badge: string }> = {
  interface: { header: '#eff6ff', border: '#2563eb', badge: '#1d4ed8' },
  strategy: { header: '#f5f3ff', border: '#7c3aed', badge: '#6d28d9' },
  service: { header: '#ecfdf5', border: '#059669', badge: '#047857' },
  controller: { header: '#f0f9ff', border: '#0284c7', badge: '#0369a1' },
  repository: { header: '#fff7ed', border: '#ea580c', badge: '#c2410c' },
  entity: { header: '#fefce8', border: '#ca8a04', badge: '#a16207' },
  enum: { header: '#fdf2f8', border: '#db2777', badge: '#be185d' },
}

const ROW_H = 17
const HEAD_H = 44

const attrLine = (a: LldClass['attributes'][number]) => `${a.visibility} ${a.name}: ${a.type}`
const methodLine = (m: LldClass['methods'][number]) => `${m.visibility} ${m.signature}: ${m.returnType}`

export function lldBoxSize(cls: LldClass): { width: number; height: number } {
  const lines = [
    cls.name,
    `«${cls.stereotype}»`,
    ...cls.attributes.map(attrLine),
    ...cls.methods.map(methodLine),
  ]
  const longest = Math.max(22, ...lines.map(l => l.length))
  const width = Math.min(390, Math.max(220, Math.ceil(longest * 6.4 + 28)))
  const attrRows = Math.max(1, cls.attributes.length)
  const methodRows = cls.stereotype === 'enum' ? 0 : Math.max(1, cls.methods.length)
  const height =
    HEAD_H +
    attrRows * ROW_H +
    12 +
    (cls.stereotype === 'enum' ? 0 : methodRows * ROW_H + 12) +
    6
  return { width, height }
}

export function lldBoxSvg(b: Box, cls: LldClass): string {
  const palette = STEREOTYPE_COLORS[cls.stereotype] ?? STEREOTYPE_COLORS.service
  const maxChars = Math.max(18, Math.floor((b.width - 24) / 6.3))
  const attrs = cls.attributes.length
    ? cls.attributes.map(attrLine)
    : ['(no stored fields)']
  const methods = cls.methods.length
    ? cls.methods.map(methodLine)
    : ['(marker / data contract)']

  const attrHeight = attrs.length * ROW_H + 12
  const sep1Y = b.y + HEAD_H
  const sep2Y = sep1Y + attrHeight

  let svg = `<rect x="${b.x}" y="${b.y}" width="${b.width}" height="${b.height}" rx="4" fill="#fff" stroke="${palette.border}" stroke-width="1.5"/>`
  svg += `<rect x="${b.x}" y="${b.y}" width="${b.width}" height="${HEAD_H}" rx="4" fill="${palette.header}"/>`
  svg += `<rect x="${b.x}" y="${b.y + HEAD_H - 4}" width="${b.width}" height="4" fill="${palette.header}"/>`
  svg += `<line x1="${b.x}" y1="${sep1Y}" x2="${b.x + b.width}" y2="${sep1Y}" stroke="${palette.border}" stroke-width="1.1"/>`

  svg += t(
    b.x + 10,
    b.y + 16,
    `«${cls.stereotype}»`,
    10,
    `font-weight="700" fill="${palette.badge}"`,
  )
  if (cls.pattern) {
    svg += t(
      b.x + b.width - 10,
      b.y + 16,
      fit(cls.pattern, 22),
      9.5,
      `text-anchor="end" fill="${MUTED}"`,
    )
  }
  svg += t(
    b.x + 10,
    b.y + 34,
    fit(cls.name, Math.max(16, Math.floor((b.width - 20) / 7.5))),
    13,
    `font-weight="700" fill="${INK}"`,
  )

  attrs.forEach((line, idx) => {
    const color = cls.attributes.length ? INK : MUTED
    svg += t(
      b.x + 10,
      sep1Y + 16 + idx * ROW_H,
      fit(line, maxChars),
      10.5,
      `font-family="${MONO}" fill="${color}"`,
    )
  })

  if (cls.stereotype !== 'enum') {
    svg += `<line x1="${b.x}" y1="${sep2Y}" x2="${b.x + b.width}" y2="${sep2Y}" stroke="${RULE}" stroke-width="1"/>`
    methods.forEach((line, idx) => {
      const color = cls.methods.length ? INK : MUTED
      svg += t(
        b.x + 10,
        sep2Y + 16 + idx * ROW_H,
        fit(line, maxChars),
        10.5,
        `font-family="${MONO}" fill="${color}"`,
      )
    })
  }
  return svg
}

export interface LldLayout {
  width: number
  height: number
  boxes: (Box & { cls: LldClass })[]
  edges: { id: string; source: string; target: string; points: Point[]; relation: LldRelation }[]
}

export async function layoutLld(model: LldModel): Promise<LldLayout> {
  if (!model.classes.length) {
    return { width: 0, height: 0, boxes: [], edges: [] }
  }
  const byId = new Map(model.classes.map(c => [c.id, c]))
  const validRelations = model.relations.filter(r => byId.has(r.from) && byId.has(r.to) && r.from !== r.to)

  const graph: ElkNode = await (await getElk()).layout<ElkNode>({
    id: 'lld-root',
    layoutOptions: {
      'elk.algorithm': 'layered',
      'elk.direction': 'DOWN',
      'elk.edgeRouting': 'ORTHOGONAL',
      'elk.layered.nodePlacement.strategy': 'NETWORK_SIMPLEX',
      'elk.layered.thoroughness': '30',
      'elk.spacing.nodeNode': '42',
      'elk.spacing.edgeEdge': '18',
      'elk.spacing.edgeNode': '26',
      'elk.layered.spacing.nodeNodeBetweenLayers': '72',
      'elk.layered.spacing.edgeNodeBetweenLayers': '34',
      'elk.aspectRatio': '1.8',
    },
    children: model.classes.map(c => ({ id: c.id, ...lldBoxSize(c) })),
    edges: validRelations.map((r, i) => ({
      id: r.id || `lr-${i}`,
      sources: [r.from],
      targets: [r.to],
    })),
  })

  const dx = 36
  const dy = 48
  const boxes: LldLayout['boxes'] = (graph.children ?? []).map(c => ({
    x: Math.round((c.x ?? 0) + dx),
    y: Math.round((c.y ?? 0) + dy),
    width: Math.round(c.width ?? 240),
    height: Math.round(c.height ?? 120),
    cls: byId.get(c.id)!,
  }))
  const edges: LldLayout['edges'] = (graph.edges ?? []).map((e: ElkExtendedEdge, i) => {
    const s = e.sections?.[0]
    const points = s
      ? [s.startPoint, ...(s.bendPoints ?? []), s.endPoint].map(p => ({
          x: Math.round((p.x + dx) * 10) / 10,
          y: Math.round((p.y + dy) * 10) / 10,
        }))
      : []
    return {
      id: e.id,
      source: validRelations[i].from,
      target: validRelations[i].to,
      points,
      relation: validRelations[i],
    }
  })
  return {
    width: Math.ceil((graph.width ?? 600) + dx * 2),
    height: Math.ceil((graph.height ?? 300) + dy + 32),
    boxes,
    edges,
  }
}

export const LLD_DEFS = `<defs>
  <marker id="lld-implements" viewBox="0 0 12 12" refX="11" refY="6" markerWidth="10" markerHeight="10" markerUnits="userSpaceOnUse" orient="auto">
    <path d="M1 1L11 6L1 11z" fill="#fff" stroke="#2563eb" stroke-width="1.4"/>
  </marker>
  <marker id="lld-assoc" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" markerUnits="userSpaceOnUse" orient="auto">
    <path d="M1 1L9 5L1 9" fill="none" stroke="#475569" stroke-width="1.5"/>
  </marker>
  <marker id="lld-comp-start" viewBox="0 0 14 10" refX="1" refY="5" markerWidth="12" markerHeight="8" markerUnits="userSpaceOnUse" orient="auto">
    <path d="M1 5L7 1L13 5L7 9z" fill="#0f766e" stroke="#0f766e"/>
  </marker>
</defs>`

export function lldEdgesSvg(edges: LldLayout['edges']): string {
  const hops = crossings(edges)
  return edges
    .filter(e => e.points.length >= 2)
    .map(e => {
      const d = pathWithHops(e.points, hops.get(e.id) ?? [])
      const dashed = e.relation.kind === 'implements'
      const stroke =
        e.relation.kind === 'implements'
          ? '#2563eb'
          : e.relation.kind === 'composition'
            ? '#0f766e'
            : '#475569'
      const markerEnd =
        e.relation.kind === 'implements' || e.relation.kind === 'extends'
          ? 'url(#lld-implements)'
          : 'url(#lld-assoc)'
      const markerStart =
        e.relation.kind === 'composition' ? 'url(#lld-comp-start)' : ''
      const mid = e.points[Math.floor(e.points.length / 2)]
      const label = e.relation.label
        ? `<rect x="${mid.x - 34}" y="${mid.y - 9}" width="68" height="16" rx="3" fill="#fff" fill-opacity=".92"/><text x="${mid.x}" y="${mid.y + 3}" text-anchor="middle" font-size="9.5" fill="${stroke}">${esc(fit(e.relation.label, 14))}</text>`
        : ''
      return `<g data-edge="${esc(e.id)}" data-s="${esc(e.source)}" data-t="${esc(e.target)}"><path d="${d}" fill="none" stroke="${stroke}" stroke-width="1.35"${dashed ? ' stroke-dasharray="5 3"' : ''}${markerStart ? ` marker-start="${markerStart}"` : ''} marker-end="${markerEnd}"/>${label}</g>`
    })
    .join('')
}

export async function renderLldDiagram(model: LldModel, meta: SheetMeta): Promise<string> {
  if (!model.classes.length) {
    return sheet(980, 220, t(48, 110, 'Add components to derive a Low-Level Design diagram.', 14, `fill="${MUTED}"`), 'Low-level design (UML)', meta)
  }
  const l = await layoutLld(model)
  const body =
    LLD_DEFS +
    lldEdgesSvg(l.edges) +
    l.boxes
      .map(
        b =>
          `<g data-node="${esc(b.cls.id)}">${lldBoxSvg(b, b.cls)}<title>${esc(`${b.cls.name} (${b.cls.stereotype}) — ${b.cls.notes}`)}</title></g>`,
      )
      .join('')
  return sheet(l.width, l.height, body, 'Low-level design (UML Class Diagram)', meta, model.solidNotes)
}
