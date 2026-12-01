// Draws the schema sheets: data model, event contracts, API contracts and stores.
import type { ElkExtendedEdge, ElkNode } from 'elkjs/lib/elk-api'
import { getElk, type Box, type Point } from '../diagram/layout.ts'
import { iconsFor, iconSvg, techLogo } from '../diagram/icons.ts'
import { crossings, pathWithHops } from '../diagram/svg.ts'
import { esc } from '../diagram/shapes.ts'
import { nodeName, wrapText, type DiagramNode } from '../diagram/model.ts'
import type { Column, EventSchema, Relation, SchemaModel, Table } from './schemaModel.ts'

const FONT = 'Inter, Roboto, Helvetica, Arial, sans-serif'
export const MONO = 'ui-monospace, Consolas, Menlo, monospace'
export const INK = '#1f2933'
export const MUTED = '#5c6773'
export const RULE = '#d5dbe1'
const PALETTE = ['#2563a8', '#0f766e', '#b45309', '#7c3aed', '#be185d', '#4d7c0f', '#0e7490', '#9f1239', '#4338ca', '#a16207', '#15803d', '#6b21a8']
export const fit = (s: string, n: number) => (s.length > n ? `${s.slice(0, n - 1)}…` : s)
export const t = (x: number, y: number, s: string, size = 11, extra = '') => `<text x="${x}" y="${y}" font-size="${size}" ${extra}>${esc(s)}</text>`

export interface SheetMeta { title: string; version: number }

/** Frame with a title block, as on an engineering drawing. */
export function sheet(width: number, height: number, body: string, name: string, meta: SheetMeta, notes: string[] = []): string {
  const rows = notes.flatMap(n => wrapText(n, 110, 3).map((line, i) => (i ? `   ${line}` : `•  ${line}`)))
  const foot = Math.max(86, rows.length * 16 + 44)
  const w = Math.max(width, 980)
  const h = height + foot
  const x = w - 400
  const y = h - 80
  const block = `<rect x="${x}" y="${y}" width="376" height="56" fill="#fff" stroke="${INK}"/><line x1="${x + 256}" y1="${y}" x2="${x + 256}" y2="${y + 56}" stroke="${INK}"/><line x1="${x + 256}" y1="${y + 28}" x2="${x + 376}" y2="${y + 28}" stroke="${INK}"/>`
    + t(x + 10, y + 22, fit(meta.title, 38), 12, `font-weight="700" fill="${INK}"`) + t(x + 10, y + 42, name, 11, `fill="${MUTED}"`)
    + t(x + 266, y + 19, `Version ${meta.version}`, 11, `fill="${INK}"`) + t(x + 266, y + 46, 'For review', 11, `fill="${MUTED}"`)
  const list = rows.map((line, i) => `<text x="36" y="${h - foot + 34 + i * 16}" font-size="11" fill="${MUTED}" xml:space="preserve">${esc(line)}</text>`).join('')
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" role="img" aria-label="${esc(`${meta.title}: ${name}`)}" font-family="${FONT}"><rect width="${w}" height="${h}" fill="#fff"/><rect x="12" y="12" width="${w - 24}" height="${h - 24}" fill="none" stroke="${INK}" stroke-width="1.2"/>${body}${list}${block}</svg>`
}

// ---- data model ----------------------------------------------------------
const ROW = 20
const HEAD = 30
const tableSize = (tb: Table) => {
  const left = Math.max(4, ...tb.columns.map(c => c.name.length))
  const right = Math.max(4, ...tb.columns.map(c => typeText(c).length))
  return { width: Math.ceil(Math.max(58 + left * 6.8 + 18 + right * 6.3 + 12, tb.name.length * 8 + 34)), height: HEAD + tb.columns.length * ROW + 6 }
}
const typeText = (c: Column) => (c.options ? fit(c.options.join(' | '), 34) : c.native) + (c.nullable ? '?' : '')
const badge = (c: Column) => (c.pk && c.ref ? 'PF' : c.pk ? 'PK' : c.ref ? 'FK' : c.unique ? 'UQ' : c.indexed ? 'IX' : '')

export interface ErdLayout {
  width: number; height: number
  tables: (Box & { table: Table })[]
  groups: (Box & { title: string; color: string; store: string })[]
  edges: { id: string; source: string; target: string; points: Point[]; relation: Relation }[]
}

/** Tries several arrangements and keeps the most compact one. */
export async function layoutErd(model: SchemaModel): Promise<ErdLayout> {
  let best: ErdLayout | null = null
  let score = Infinity
  for (const direction of ['RIGHT', 'DOWN']) for (const placement of ['NETWORK_SIMPLEX', 'BRANDES_KOEPF']) {
    const l = await arrangeErd(model, direction, placement)
    // Area, penalised for sheets far from a landscape page and for crossing lines.
    const shape = Math.max(1, l.width / l.height / 2, (1.1 * l.height) / l.width)
    const crossed = [...crossings(l.edges).values()].flat().length
    const s = l.width * l.height * shape * (1 + crossed * 0.02)
    if (s < score) { best = l; score = s }
  }
  return best!
}

async function arrangeErd(model: SchemaModel, direction: string, placement: string): Promise<ErdLayout> {
  const contexts = [...new Set(model.tables.map(x => `${x.store}|${x.context}`))]
  const relations = model.relations.filter(r => r.from !== r.to)
  const graph: ElkNode = await (await getElk()).layout<ElkNode>({
    id: 'root',
    layoutOptions: {
      'elk.algorithm': 'layered', 'elk.direction': direction, 'elk.layered.nodePlacement.strategy': placement, 'elk.edgeRouting': 'ORTHOGONAL', 'elk.hierarchyHandling': 'INCLUDE_CHILDREN',
      'elk.json.edgeCoords': 'ROOT', 'elk.json.shapeCoords': 'ROOT', 'elk.layered.thoroughness': '40', 'elk.layered.mergeEdges': 'false',
      'elk.spacing.nodeNode': '34', 'elk.spacing.edgeEdge': '14', 'elk.spacing.edgeNode': '22', 'elk.layered.spacing.nodeNodeBetweenLayers': '64',
      'elk.layered.spacing.edgeEdgeBetweenLayers': '14', 'elk.layered.spacing.edgeNodeBetweenLayers': '30', 'elk.padding': '[top=0,left=0,bottom=0,right=0]',
      'elk.spacing.componentComponent': '34', 'elk.aspectRatio': '1.8',
    },
    children: contexts.map(c => ({
      id: `ctx:${c}`,
      layoutOptions: { 'elk.layered.nodePlacement.strategy': placement, 'elk.padding': '[top=48,left=24,bottom=24,right=24]', 'elk.spacing.nodeNode': '30', 'elk.spacing.edgeNode': '22', 'elk.layered.spacing.nodeNodeBetweenLayers': '64', 'elk.layered.spacing.edgeNodeBetweenLayers': '30' },
      children: model.tables.filter(x => `${x.store}|${x.context}` === c).map(x => ({ id: x.name, ...tableSize(x) })),
    })),
    edges: relations.map((r, i) => ({ id: `r${i}`, sources: [r.to], targets: [r.from] })),
  })
  const dx = 40
  const dy = 64
  const tables: ErdLayout['tables'] = []
  const groups: ErdLayout['groups'] = []
  ;(graph.children ?? []).forEach((g, i) => {
    const [store, title] = contexts[i].split('|')
    groups.push({ x: g.x! + dx, y: g.y! + dy, width: g.width!, height: g.height!, title, store, color: PALETTE[i % PALETTE.length] })
    for (const c of g.children ?? []) tables.push({ x: c.x! + dx, y: c.y! + dy, width: c.width!, height: c.height!, table: model.tables.find(x => x.name === c.id)! })
  })
  const edges = (graph.edges ?? []).map((e: ElkExtendedEdge, i) => {
    const s = e.sections![0]
    const points = [s.startPoint, ...(s.bendPoints ?? []), s.endPoint].map(p => ({ x: Math.round((p.x + dx) * 10) / 10, y: Math.round((p.y + dy) * 10) / 10 }))
    return { id: e.id, source: relations[i].to, target: relations[i].from, points, relation: relations[i] }
  })
  return { width: graph.width! + dx * 2, height: graph.height! + dy + 24, tables, groups, edges }
}

/** Crow's-foot mark at a line end; (dx, dy) points away from the table. */
export function mark(p: Point, next: Point, many: boolean, optional: boolean): string {
  // Follow the dominant axis: routing leaves sub-pixel noise on the other one.
  const across = Math.abs(next.x - p.x) >= Math.abs(next.y - p.y)
  const ux = across ? Math.sign(next.x - p.x) : 0
  const uy = across ? 0 : Math.sign(next.y - p.y)
  const at = (along: number, side: number) => `${p.x + ux * along + uy * side} ${p.y + uy * along + ux * side}`
  const stroke = `fill="none" stroke="${INK}" stroke-width="1.2"`
  const bar = (d: number) => `<path d="M${at(d, -5)}L${at(d, 5)}" ${stroke}/>`
  const foot = many ? `<path d="M${at(0, -6)}L${at(10, 0)}L${at(0, 6)}M${at(0, 0)}L${at(10, 0)}" ${stroke}/>` : bar(6)
  const [cx, cy] = at(14, 0).split(' ')
  return foot + (optional ? `<circle cx="${cx}" cy="${cy}" r="4" fill="#fff" stroke="${INK}" stroke-width="1.2"/>` : bar(many ? 13 : 11))
}

export function tableSvg(b: Box, tb: Table, color: string): string {
  const self = new Set(tb.columns.filter(c => c.ref === tb.name).map(c => c.name))
  const rows = tb.columns.map((c, i) => {
    const y = HEAD + i * ROW
    const tag = badge(c)
    return `${i % 2 ? `<rect x="1" y="${y}" width="${b.width - 2}" height="${ROW}" fill="#f6f8fa"/>` : ''}`
      + (tag ? `<rect x="8" y="${y + 4}" width="24" height="13" rx="2" fill="${c.pk ? color : '#fff'}" stroke="${color}"/><text x="20" y="${y + 13.7}" text-anchor="middle" font-size="8.5" font-weight="700" fill="${c.pk ? '#fff' : color}">${tag}</text>` : '')
      + t(40, y + 14.5, c.name + (self.has(c.name) ? ' ↺' : ''), 11.5, `fill="${INK}"${c.pk ? ' font-weight="700"' : ''}`)
      + `<text x="${b.width - 10}" y="${y + 14.5}" text-anchor="end" font-size="10.5" font-family="${MONO}" fill="${MUTED}">${esc(typeText(c))}</text>`
  }).join('')
  return `<g data-node="${esc(tb.name)}" transform="translate(${b.x} ${b.y})"><rect width="${b.width}" height="${b.height}" fill="#fff" stroke="${color}" stroke-width="1.3"${tb.proposed ? ' stroke-dasharray="6 3"' : ''}/><rect width="${b.width}" height="${HEAD - 4}" fill="${color}"/>${t(12, 17.5, tb.name + (tb.proposed ? '  (proposed)' : ''), 12.5, 'font-weight="700" fill="#fff"')}${rows}</g>`
}

export function contextSvg(g: Box & { title: string; color: string }, node: DiagramNode): string {
  const logo = techLogo(node)
  return `<rect x="${g.x}" y="${g.y}" width="${g.width}" height="${g.height}" rx="4" fill="${g.color}" fill-opacity=".045" stroke="${g.color}" stroke-opacity=".5"/>${t(g.x + 14, g.y + 22, g.title, 13, `font-weight="700" fill="${g.color}"`)}`
    + (logo ? iconSvg(logo, g.x + 22, g.y + 35, 15, 14) : '') + t(g.x + (logo ? 34 : 14), g.y + 38, fit(nodeName(node).split('·')[0].trim(), 24), 10, `fill="${MUTED}"`)
}

export async function renderErd(model: SchemaModel, nodes: DiagramNode[], meta: SheetMeta): Promise<string> {
  const l = await layoutErd(model)
  const byId = new Map(nodes.map(n => [n.id, n]))
  const color = new Map(l.groups.map(g => [`${g.store}|${g.title}`, g.color]))
  const groups = l.groups.map(g => contextSvg(g, byId.get(g.store)!)).join('')
  const hops = crossings(l.edges)
  const wires = l.edges.map(e => {
    const n = e.points.length
    const r = e.relation
    return `<g data-edge="${e.id}" data-s="${esc(e.source)}" data-t="${esc(e.target)}"><path d="${pathWithHops(e.points, hops.get(e.id) ?? [])}" fill="none" stroke="${r.enforced ? INK : '#7b8794'}" stroke-width="1.2"${r.enforced ? '' : ' stroke-dasharray="5 4"'}/><path d="${e.points.map((p, i) => `${i ? 'L' : 'M'}${p.x} ${p.y}`).join('')}" fill="none" stroke="transparent" stroke-width="9" pointer-events="stroke"/>${mark(e.points[0], e.points[1], false, r.optional)}${mark(e.points[n - 1], e.points[n - 2], !r.one, true)}<title>${esc(`${r.from}.${r.column} → ${r.to} (${r.enforced ? 'foreign key' : 'logical reference, no foreign key'})`)}</title></g>`
  }).join('')
  const tables = l.tables.map(b => tableSvg(b, b.table, color.get(`${b.table.store}|${b.table.context}`)!)).join('')
  const ky = l.height - 2
  const legend = `<g font-size="10.5" fill="${MUTED}">${t(40, ky, 'PK primary key · FK reference · PF both · UQ unique · IX indexed · ? nullable · ↺ self reference')}<path d="M590 ${ky - 4}h34" stroke="${INK}" stroke-width="1.2"/>${t(630, ky, 'foreign key')}<path d="M706 ${ky - 4}h34" stroke="#7b8794" stroke-width="1.2" stroke-dasharray="5 4"/>${t(746, ky, 'logical reference')}</g>`
  return sheet(l.width, l.height + 8, t(40, 44, 'Data model', 20, `font-weight="700" fill="${INK}"`) + groups + wires + tables + legend, 'Data model (crow’s foot)', meta, model.assumptions)
}

// ---- event contracts -----------------------------------------------------
export const CHIP_W = 210
export const CHIP_H = 44
export function chip(x: number, y: number, n: DiagramNode, fill: string): string {
  const icon = iconsFor(n)[0]
  const lines = wrapText(nodeName(n), 24, 2)
  return `<rect x="${x}" y="${y}" width="${CHIP_W}" height="${CHIP_H}" rx="3" fill="${fill}" stroke="${INK}" stroke-width="1.1"/>${iconSvg(icon, x + 24, y + CHIP_H / 2, 24, 24)}`
    + lines.map((line, i) => t(x + 46, y + CHIP_H / 2 + 4 - (lines.length - 1) * 7 + i * 14, line, 11.5, `fill="${INK}"`)).join('')
}

export const EVENT_W = 380
export function eventCard(e: EventSchema): Card {
  const cw = EVENT_W
  const data = e.fields.slice(5)
  const card = 62 + data.length * 18 + 40
  const draw = (x: number, y: number) => {
  return `<rect x="${x}" y="${y}" width="${cw}" height="${card}" fill="#fff" stroke="#c2410c" stroke-width="1.3"${e.proposed ? ' stroke-dasharray="6 3"' : ''}/><rect x="${x}" y="${y}" width="${cw}" height="28" fill="#c2410c"/>`
      + t(x + 12, y + 19, e.name + (e.proposed ? '  (proposed)' : ''), 13, 'font-weight="700" fill="#fff"')
      + `<text x="${x + cw - 12}" y="${y + 19}" text-anchor="end" font-size="10.5" font-family="${MONO}" fill="#fff">${esc(e.topic)}</text>`
      + t(x + 12, y + 47, 'Envelope: event_id, event_type, schema_version, occurred_at, trace_id', 10, `fill="${MUTED}"`)
      + `<line x1="${x}" y1="${y + 56}" x2="${x + cw}" y2="${y + 56}" stroke="${RULE}"/>`
      + data.map((c, i) => t(x + 12, y + 74 + i * 18, c.name, 11.5, `fill="${INK}"${c.name === e.key ? ' font-weight="700"' : ''}`)
        + `<text x="${x + cw - 12}" y="${y + 74 + i * 18}" text-anchor="end" font-size="10.5" font-family="${MONO}" fill="${MUTED}">${esc(c.native + (c.nullable ? '?' : ''))}</text>`).join('')
      + `<rect x="${x + 1}" y="${y + card - 27}" width="${cw - 2}" height="26" fill="#fff7ed"/>` + t(x + 12, y + card - 10, `Partition key: ${e.key} · Delivery: at least once`, 10.5, `fill="${INK}"`)
  }
  return { height: card, draw }
}

export function renderEvents(model: SchemaModel, nodes: DiagramNode[], meta: SheetMeta): string {
  const byId = new Map(nodes.map(n => [n.id, n]))
  const W = 1220
  const px = 40
  const cx = 420
  const cw = 380
  const kx = W - 40 - CHIP_W
  let y = 96
  let body = t(40, 44, 'Event contracts', 20, `font-weight="700" fill="${INK}"`)
    + ['Producer', 'Event and payload', 'Consumers'].map((s, i) => t([px, cx, kx][i], 78, s, 12, `font-weight="700" fill="${MUTED}"`)).join('')
  const arrow = `<defs><marker id="ev" viewBox="0 0 10 10" refX="9.5" refY="5" markerWidth="8" markerHeight="8" markerUnits="userSpaceOnUse" orient="auto"><path d="M0 1L10 5L0 9z" fill="#c2410c"/></marker></defs>`
  for (const e of model.events) {
    const data = e.fields.slice(5)
    const card = 62 + data.length * 18 + 40
    const stack = (k: number) => k * CHIP_H + (k - 1) * 12
    const h = Math.max(card, stack(Math.max(1, e.producers.length)), stack(Math.max(1, e.consumers.length)))
    const mid = y + h / 2
    const top = mid - card / 2
    const line = (x1: number, y1: number, x2: number, y2: number, bend: number) =>
      `<path d="M${x1} ${y1}${y1 === y2 ? '' : `H${bend}V${y2}`}H${x2}" fill="none" stroke="#c2410c" stroke-width="1.3" stroke-dasharray="5 3" marker-end="url(#ev)"/>`
    // Each arrow meets the card at its own height, so no two share a line.
    const spread = (i: number, count: number) => top + (card * (i + 1)) / (count + 1)
    e.producers.forEach((id, i) => {
      const cy = mid - stack(e.producers.length) / 2 + i * (CHIP_H + 12)
      body += chip(px, cy, byId.get(id)!, '#fff4e5') + line(px + CHIP_W, cy + CHIP_H / 2, cx, e.producers.length === 1 ? cy + CHIP_H / 2 : spread(i, e.producers.length), px + CHIP_W + 70 + i * 14)
    })
    e.consumers.forEach((id, i) => {
      const n = e.consumers.length
      const cy = mid - stack(n) / 2 + i * (CHIP_H + 12)
      const bend = i < n / 2 ? cx + cw + 40 + i * 14 : cx + cw + 40 + (n - 1 - i) * 14
      body += chip(kx, cy, byId.get(id)!, '#eef5fc') + line(cx + cw, n === 1 ? cy + CHIP_H / 2 : spread(i, n), kx, cy + CHIP_H / 2, bend)
    })
    if (!e.consumers.length) body += t(kx, mid + 4, 'No consumer in this design', 11, `fill="${MUTED}" font-style="italic"`)
    body += eventCard(e).draw(cx, top)
    y += h + 34
  }
  if (!model.events.length) body += t(40, 120, 'This design has no event broker, so there are no event contracts.', 13, `fill="${MUTED}"`)
  return sheet(W, Math.max(y, 170), arrow + body, 'Event contracts', meta, model.assumptions.filter(a => /Delivery/.test(a)))
}

// ---- cards in columns ----------------------------------------------------
export interface Card { height: number; draw: (x: number, y: number) => string }
/** Puts each card in the shortest column. */
function masonry(cards: Card[], columns: number, width: number, top: number): { body: string; height: number } {
  const heights = Array.from({ length: columns }, () => top)
  let body = ''
  for (const c of cards) {
    const i = heights.indexOf(Math.min(...heights))
    body += c.draw(40 + i * (width + 24), heights[i])
    heights[i] += c.height + 24
  }
  return { body, height: Math.max(...heights) }
}
const METHOD: Record<string, string> = { GET: '#2563a8', POST: '#15803d', PUT: '#b45309', PATCH: '#7c3aed', DELETE: '#be123c', WS: '#0e7490' }
const CARD_W = 480

export function apiCards(model: SchemaModel, nodes: DiagramNode[]): (Card & { label: string; id: string })[] {
  const byId = new Map(nodes.map(n => [n.id, n]))
  return model.apis.map(api => {
    const n = byId.get(api.service)!
    const callers = wrapText(api.callers.length ? `Called by: ${api.callers.map(c => nodeName(byId.get(c)!)).join(', ')}` : 'No caller in this design yet', 76, 2)
    const head = 48 + callers.length * 14 + 8
    return {
      label: nodeName(n),
      id: api.id ?? `apis:${api.service}`,
      height: head + api.endpoints.length * 66 + 8,
      draw: (x: number, y: number) => `<rect x="${x}" y="${y}" width="${CARD_W}" height="${head + api.endpoints.length * 66 + 8}" fill="#fff" stroke="${INK}" stroke-width="1.2"/><rect x="${x}" y="${y}" width="${CARD_W}" height="40" fill="#fff4e5" stroke="${INK}" stroke-width="1.2"/>${iconSvg(iconsFor(n)[0], x + 24, y + 20, 24, 24)}`
        + t(x + 46, y + 25, fit(nodeName(n), 46), 14, `font-weight="700" fill="${INK}"`)
        + callers.map((line, i) => t(x + 14, y + 57 + i * 14, line, 10.5, `fill="${MUTED}"`)).join('')
        + api.endpoints.map((e, i) => {
          const ey = y + head + i * 66
          return `<line x1="${x}" y1="${ey}" x2="${x + CARD_W}" y2="${ey}" stroke="${RULE}"/><rect x="${x + 14}" y="${ey + 9}" width="54" height="18" rx="3" fill="${METHOD[e.method] ?? INK}"/><text x="${x + 41}" y="${ey + 22}" text-anchor="middle" font-size="10.5" font-weight="700" fill="#fff">${e.method}</text>`
            + t(x + 78, ey + 22.5, fit(e.path, 54), 12, `font-family="${MONO}" fill="${INK}"`)
            + t(x + 14, ey + 43, 'Request', 10, `fill="${MUTED}"`) + t(x + 78, ey + 43, e.request === '-' ? 'none' : fit(e.request, 66), 10.5, `font-family="${MONO}" fill="${INK}"`)
            + t(x + 14, ey + 58, 'Response', 10, `fill="${MUTED}"`) + t(x + 78, ey + 58, fit(e.response, 66), 10.5, `font-family="${MONO}" fill="${INK}"`)
        }).join(''),
    }
  })
}

export function renderApis(model: SchemaModel, nodes: DiagramNode[], meta: SheetMeta): string {
  const cards = apiCards(model, nodes)
  const { body, height } = masonry(cards, 3, CARD_W, 70)
  const none = cards.length ? '' : t(40, 100, 'No service in this design has a recognised API.', 13, `fill="${MUTED}"`)
  return sheet(80 + CARD_W * 3 + 48, Math.max(height, 150), t(40, 44, 'API contracts', 20, `font-weight="700" fill="${INK}"`) + body + none, 'API contracts', meta,
    ['Paths under /v1 are public and pass through the gateway; /internal paths are reachable only between services.', 'Lists use cursor pagination. Retried writes carry an Idempotency-Key.'])
}

const STORE: Record<string, [string, string]> = { cache: ['#b91c1c', 'Cache'], files: ['#4d7c0f', 'Object storage'], index: ['#7c3aed', 'Search index'], warehouse: ['#2563a8', 'Analytics table'] }
export function storeCards(model: SchemaModel, nodes: DiagramNode[]): (Card & { label: string; id: string })[] {
  const byId = new Map(nodes.map(n => [n.id, n]))
  return model.stores.map(card => {
    const n = byId.get(card.store)!
    const [color, label] = STORE[card.kind]
    const tall = card.kind === 'cache' || card.kind === 'files'
    const row = tall ? 52 : 22
    const height = 50 + card.rows.length * row + 8
    const width = 560
    return {
      label: `${nodeName(n)}: ${card.title}`,
      id: card.id ?? `stores:${card.store}:${card.title}`,
      height,
      draw: (x: number, y: number) => `<rect x="${x}" y="${y}" width="${width}" height="${height}" fill="#fff" stroke="${color}" stroke-width="1.3"/><rect x="${x}" y="${y}" width="${width}" height="42" fill="${color}" fill-opacity=".08"/>${iconSvg(iconsFor(n)[0], x + 26, y + 21, 26, 26)}`
        + t(x + 50, y + 19, fit(nodeName(n), 52), 13, `font-weight="700" fill="${INK}"`) + t(x + 50, y + 34, `${label}: ${card.title}`, 10.5, `fill="${color}"`)
        + card.rows.map(([a, b, c], i) => {
          const ry = y + 50 + i * row
          return (i ? `<line x1="${x + 12}" y1="${ry}" x2="${x + width - 12}" y2="${ry}" stroke="${RULE}"/>` : '') + (tall
            ? t(x + 14, ry + 16, fit(a, 72), 12, `font-family="${MONO}" font-weight="700" fill="${INK}"`) + t(x + 14, ry + 31, fit(b, 88), 11, `fill="${INK}"`) + t(x + 14, ry + 45, fit(c, 92), 10.5, `fill="${MUTED}"`)
            : t(x + 14, ry + 15, fit(a, 31), 11.5, `fill="${INK}"`) + t(x + 210, ry + 15, fit(b, 35), 10.5, `font-family="${MONO}" fill="${MUTED}"`) + t(x + 440, ry + 15, fit(c, 20), 10.5, `fill="${color}"`))
        }).join(''),
    }
  })
}

export function renderStores(model: SchemaModel, nodes: DiagramNode[], meta: SheetMeta): string {
  const cards = storeCards(model, nodes)
  const { body, height } = masonry(cards, 2, 560, 70)
  const none = cards.length ? '' : t(40, 100, 'This design has no cache, object storage, search index or warehouse.', 13, `fill="${MUTED}"`)
  return sheet(80 + 560 * 2 + 24, Math.max(height, 150), t(40, 44, 'Caches, files, search and analytics', 20, `font-weight="700" fill="${INK}"`) + body + none, 'Non-relational stores', meta,
    ['Caches, indexes and analytics tables are derived: each can be rebuilt from its source of record.'])
}
