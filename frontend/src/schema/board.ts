// Lays the schema sheets out as separate boxes for the white board. Pure geometry and markup.
import type { Point } from '../diagram/layout.ts'
import { esc } from '../diagram/shapes.ts'
import { edgeText, FLOWS, flowOf, nodeName, protocolTag, shapeOf, wrapText, type DiagramEdge, type DiagramNode, type Flow } from '../diagram/model.ts'
import { apiCards, CHIP_H, CHIP_W, chip, contextSvg, eventCard, EVENT_W, fit, INK, layoutErd, mark, MUTED, RULE, storeCards, t, tableSvg, type Card } from './schemaSvg.ts'
import { COST_W, costCards } from '../cost/costCards.ts'
import type { CostReport, Currency } from '../cost/model.ts'
import { LLD_DEFS } from '../lld/lldSvg.ts'
import { WORKFLOW_DEFS } from '../workflow/workflowSvg.ts'
import type { SchemaModel } from './schemaModel.ts'
import { SHEET_WHY, whyConnection, type SheetId } from './why.ts'

export interface BoardBox { id: string; frame: string; label: string; x: number; y: number; width: number; height: number; svg: string; fixed?: boolean; numbers?: number[] }
export interface BoardFrame { id: string; sheet: SheetId; title: string; why: string; x: number; y: number; width: number; height: number }
export interface BoardLink { id: string; from: string; to: string; points: Point[]; color: string; dash: string; feet?: { one: boolean; optional: boolean }; markerEnd?: string; markerStart?: string; label?: string }
export interface Board { frames: BoardFrame[]; boxes: BoardBox[]; links: BoardLink[]; width: number; height: number }

const PAD = 40
const HEAD = 100
const GAP = 120

type Draft = { width: number; height: number; boxes: Omit<BoardBox, 'frame'>[]; links: BoardLink[] }

type BoardCard = Card & { label: string; id: string; numbers?: number[] }
function columns(cards: BoardCard[], count: number, width: number): Draft {
  const used = Math.max(1, Math.min(count, cards.length))
  const heights = Array.from({ length: used }, () => 0)
  if (!cards.length) return { width: 0, height: 0, boxes: [], links: [] }
  const boxes = cards.map(c => {
    const k = heights.indexOf(Math.min(...heights))
    const box = { id: c.id, label: c.label, numbers: c.numbers, x: k * (width + 28), y: heights[k], width, height: c.height, svg: c.draw(0, 0) }
    heights[k] += c.height + 28
    return box
  })
  return { width: used * (width + 28) - 28, height: Math.max(...heights) - 28, boxes, links: [] }
}

const sheetText = (s: SheetId, schema: SchemaModel) => schema.board?.frames[`frame:${s}`] ?? SHEET_WHY[s]

// ---- connections ---------------------------------------------------------
const LIST_W = 640
function connectionCards(nodes: DiagramNode[], edges: DiagramEdge[], schema: SchemaModel): BoardCard[] {
  const byId = new Map(nodes.map(n => [n.id, n]))
  const groups = new Map<Flow, { n: number; title: string; tag: string; lines: string[] }[]>()
  edges.forEach((e, i) => {
    const s = byId.get(e.source_id)
    const d = byId.get(e.target_id)
    if (!s || !d) return
    const flow = shapeOf(s) === 'band' || shapeOf(d) === 'band' ? 'request' : flowOf(e, s, d)
    const text = [...wrapText(edgeText(e, s, d), 96, 2), ...wrapText(`Why: ${whyConnection(e, s, d, schema)}`, 94, 3)]
    groups.set(flow, [...(groups.get(flow) ?? []), { n: i + 1, title: `${nodeName(s)} → ${nodeName(d)}`, tag: protocolTag(e), lines: text }])
  })
  return (Object.keys(FLOWS) as Flow[]).filter(f => groups.has(f)).map(f => {
    const rows = groups.get(f)!
    const { color, name } = FLOWS[f]
    const heights = rows.map(r => 30 + r.lines.length * 15 + 8)
    return {
      label: name,
      id: `connections:${f}`,
      numbers: rows.map(r => r.n),
      height: 38 + heights.reduce((a, b) => a + b, 0) + 4,
      draw: (x, y) => {
        let ry = y + 38
        const body = rows.map((r, i) => {
          const why = r.lines.findIndex(l => l.startsWith('Why: '))
          const part = (i ? `<line x1="${x + 12}" y1="${ry}" x2="${x + LIST_W - 12}" y2="${ry}" stroke="${RULE}"/>` : '')
            + `<rect x="${x + 14}" y="${ry + 9}" width="30" height="20" rx="10" fill="${color}"/><text x="${x + 29}" y="${ry + 23}" text-anchor="middle" font-size="11" font-weight="700" fill="#fff">${r.n}</text>`
            + t(x + 54, ry + 23, fit(r.title, 78), 12.5, `font-weight="700" fill="${INK}"`)
            + `<text x="${x + LIST_W - 14}" y="${ry + 23}" text-anchor="end" font-size="10.5" fill="${color}">${esc(r.tag)}</text>`
            + r.lines.map((l, k) => t(x + 54, ry + 41 + k * 15, l, 11.5, `fill="${k < why ? INK : MUTED}"`)).join('')
          ry += heights[i]
          return part
        }).join('')
        const h = ry - y + 4
        return `<rect x="${x}" y="${y}" width="${LIST_W}" height="${h}" fill="#fff" stroke="${color}" stroke-width="1.3"/><rect x="${x}" y="${y}" width="${LIST_W}" height="34" fill="${color}"/>`
          + t(x + 14, y + 22, `${name} (${rows.length})`, 13.5, 'font-weight="700" fill="#fff"') + body
      },
    }
  })
}

/** The list of sheets, each with the reason it exists. */
function indexCard(present: SheetId[], schema: SchemaModel): BoardCard {
  const rows = present.filter(s => s !== 'connections').map(s => ({ title: fit(sheetText(s, schema).title, 70), lines: wrapText(`Why: ${sheetText(s, schema).why}`, 98, 4) }))
  const heights = rows.map(r => 26 + r.lines.length * 15 + 8)
  return {
    label: 'On this board',
    id: 'connections:index',
    height: 38 + heights.reduce((a, b) => a + b, 0) + 6,
    draw: (x, y) => {
      let ry = y + 38
      const body = rows.map((r, i) => {
        const part = t(x + 14, ry + 19, r.title, 13, `font-weight="700" fill="${INK}"`) + r.lines.map((l, k) => t(x + 14, ry + 37 + k * 15, l, 11.5, `fill="${MUTED}"`)).join('')
        ry += heights[i]
        return part
      }).join('')
      return `<rect x="${x}" y="${y}" width="${LIST_W}" height="${ry - y + 6}" fill="#fff" stroke="${INK}" stroke-width="1.3"/><rect x="${x}" y="${y}" width="${LIST_W}" height="34" fill="${INK}"/>` + t(x + 14, y + 22, 'On this board', 13.5, 'font-weight="700" fill="#fff"') + body
    },
  }
}

// ---- data model ----------------------------------------------------------
async function dataModel(model: SchemaModel, nodes: DiagramNode[]): Promise<Draft> {
  const l = await layoutErd(model)
  const boxOf = (name: string) => model.tables.find(t => t.name === name)?.id ?? `data:${name}`
  const [dx, dy] = [40, 64] // the sheet's own margin
  const byId = new Map(nodes.map(n => [n.id, n]))
  const color = new Map(l.groups.map(g => [`${g.store}|${g.title}`, g.color]))
  return {
    width: l.width - dx * 2, height: l.height - dy - 24,
    boxes: [
      ...l.groups.map((g, i) => ({ id: `data:context${i}`, label: g.title, x: g.x - dx, y: g.y - dy, width: g.width, height: g.height, svg: contextSvg({ ...g, x: 0, y: 0 }, byId.get(g.store)!), fixed: true })),
      ...l.tables.map(b => ({ id: boxOf(b.table.name), label: b.table.name, x: b.x - dx, y: b.y - dy, width: b.width, height: b.height, svg: tableSvg({ x: 0, y: 0, width: b.width, height: b.height }, b.table, color.get(`${b.table.store}|${b.table.context}`)!) })),
    ],
    links: l.edges.map(e => ({
      id: `data:${e.id}`, from: boxOf(e.source), to: boxOf(e.target), points: e.points.map(p => ({ x: p.x - dx, y: p.y - dy })),
      color: e.relation.enforced ? INK : '#7b8794', dash: e.relation.enforced ? '' : '5 4', feet: { one: e.relation.one, optional: e.relation.optional },
    })),
  }
}

// ---- events --------------------------------------------------------------
function events(model: SchemaModel, nodes: DiagramNode[]): Draft {
  const byId = new Map(nodes.map(n => [n.id, n]))
  const cx = CHIP_W + 130
  const kx = cx + EVENT_W + 130
  const boxes: Draft['boxes'] = []
  const links: BoardLink[] = []
  const stack = (k: number) => k * CHIP_H + (k - 1) * 14
  const style = { color: FLOWS.event.color, dash: '5 3' }
  let y = 0
  for (const e of model.events) {
    const card = eventCard(e)
    const h = Math.max(card.height, stack(Math.max(1, e.producers.length)), stack(Math.max(1, e.consumers.length)))
    const mid = y + h / 2
    const top = mid - card.height / 2
    const id = e.id ?? `events:${e.broker}:${e.name}`
    boxes.push({ id, label: e.name, x: cx, y: top, width: EVENT_W, height: card.height, svg: card.draw(0, 0) })
    // One arrow runs straight; several spread over the card so no two share a line.
    const spread = (i: number, n: number) => n === 1 ? mid : top + (card.height * (i + 1)) / (n + 1)
    e.producers.forEach((p, i) => {
      const py = mid - stack(e.producers.length) / 2 + i * (CHIP_H + 14)
      boxes.push({ id: `${id}:from:${p}`, label: nodeName(byId.get(p)!), x: 0, y: py, width: CHIP_W, height: CHIP_H, svg: chip(0, 0, byId.get(p)!, '#fff4e5') })
      const bend = CHIP_W + 50 + i * 12
      const to = spread(i, e.producers.length)
      links.push({ id: `${id}:in:${p}`, from: `${id}:from:${p}`, to: id, points: [{ x: CHIP_W, y: py + CHIP_H / 2 }, { x: bend, y: py + CHIP_H / 2 }, { x: bend, y: to }, { x: cx, y: to }], ...style })
    })
    e.consumers.forEach((c, i) => {
      const n = e.consumers.length
      const py = mid - stack(n) / 2 + i * (CHIP_H + 14)
      boxes.push({ id: `${id}:to:${c}`, label: nodeName(byId.get(c)!), x: kx, y: py, width: CHIP_W, height: CHIP_H, svg: chip(0, 0, byId.get(c)!, '#eef5fc') })
      const bend = cx + EVENT_W + 40 + (i < n / 2 ? i : n - 1 - i) * 12
      links.push({ id: `${id}:out:${c}`, from: id, to: `${id}:to:${c}`, points: [{ x: cx + EVENT_W, y: spread(i, n) }, { x: bend, y: spread(i, n) }, { x: bend, y: py + CHIP_H / 2 }, { x: kx, y: py + CHIP_H / 2 }], ...style })
    })
    y += h + 36
  }
  return { width: kx + CHIP_W, height: Math.max(0, y - 36), boxes, links }
}

// ---- notes ---------------------------------------------------------------
const NOTE_W = 380
function noteCard(n: { id: string; title: string; text: string }): BoardCard {
  const lines = n.text.split('\n').flatMap(l => (l.trim() ? wrapText(l, 56, 40) : ['']))
  const height = 46 + Math.max(1, lines.length) * 16 + 12
  return {
    id: n.id, label: n.title, height,
    draw: (x, y) => `<rect x="${x}" y="${y}" width="${NOTE_W}" height="${height}" fill="#fff8db" stroke="#b7951f" stroke-width="1.3"/>` + t(x + 14, y + 24, fit(n.title, 48), 14, `font-weight="700" fill="${INK}"`)
      + lines.map((l, i) => t(x + 14, y + 50 + i * 16, l, 12, `fill="${INK}"`)).join(''),
  }
}

// ---- board ---------------------------------------------------------------
export async function buildBoard(nodes: DiagramNode[], edges: DiagramEdge[], schema: SchemaModel, cost?: { report: CostReport; currency?: Currency } | null): Promise<Board> {
  const drafts: [SheetId, Draft][] = []
  if (schema.tables.length) drafts.push(['data', await dataModel(schema, nodes)])
  if (schema.events.length) drafts.push(['events', events(schema, nodes)])
  if (schema.apis.length) drafts.push(['apis', columns(apiCards(schema, nodes), 2, 480)])
  if (schema.stores.length) drafts.push(['stores', columns(storeCards(schema, nodes), 2, 560)])
  if (cost) drafts.push(['cost', columns(costCards(cost.report, cost.currency).filter(c => !schema.board?.hidden.includes(c.id)), 4, COST_W)])
  const notes = schema.board?.notes ?? []
  if (notes.length) drafts.push(['notes', columns(notes.map(noteCard), 3, NOTE_W)])
  const hidden = new Set(schema.board?.hidden ?? [])
  for (let i = drafts.length - 1; i >= 0; i--) if (hidden.has(`frame:${drafts[i][0]}`) || !drafts[i][1].boxes.length) drafts.splice(i, 1)
  const cards = connectionCards(nodes, edges, schema)
  const lists = hidden.has('frame:connections') ? [] : [...(drafts.length && cards.length ? [indexCard(drafts.map(d => d[0]), schema)] : []), ...cards].filter(c => !hidden.has(c.id))
  const board: Board = { frames: [], boxes: [], links: [], width: 0, height: 0 }
  if (!lists.length && !drafts.length) return board
  const all: [SheetId, Draft][] = [...(lists.length ? [['connections', columns(lists, 4, LIST_W)] as [SheetId, Draft]] : []), ...drafts]

  let x = 0
  let y = 0
  let row = 0
  const limit = Math.max(4000, ...all.map(([, d]) => d.width + PAD * 2))
  for (const [sheet, d] of all) {
    const width = Math.max(d.width, 520) + PAD * 2
    const height = d.height + HEAD + PAD
    // The connection list and the data model each get a row of their own.
    if (x > 0 && (x + width > limit || sheet === 'data' || board.frames[board.frames.length - 1]?.sheet === 'data')) { x = 0; y += row + GAP; row = 0 }
    const frame = `frame:${sheet}`
    board.frames.push({ id: frame, sheet, title: sheetText(sheet, schema).title, why: sheetText(sheet, schema).why, x, y, width, height })
    for (const b of d.boxes) board.boxes.push({ ...b, frame, x: b.x + PAD, y: b.y + HEAD })
    for (const l of d.links) board.links.push({ ...l, points: l.points.map(p => ({ x: p.x + x + PAD, y: p.y + y + HEAD })) })
    board.width = Math.max(board.width, x + width)
    x += width + GAP
    row = Math.max(row, height)
  }
  board.height = y + row
  return board
}

export type Spot = { x: number; y: number }
/** Where everything is once the reader's own moves are applied; board coordinates. */
export function placeBoard(board: Board, moved: Record<string, Spot>) {
  const frames = new Map(board.frames.map(f => [f.id, { ...f, ...moved[f.id] }]))
  const boxes = new Map(board.boxes.map(b => {
    const f = frames.get(b.frame)!
    const p = moved[b.id] ?? b
    return [b.id, { ...b, x: f.x + p.x, y: f.y + p.y, moved: b.id in moved }]
  }))
  const links = board.links.map(l => {
    const [a, b] = [boxes.get(l.from)!, boxes.get(l.to)!]
    if (!a.moved && !b.moved) {
      const f = frames.get(a.frame)!
      const home = board.frames.find(x => x.id === a.frame)!
      return { ...l, points: l.points.map(p => ({ x: p.x + f.x - home.x, y: p.y + f.y - home.y })) }
    }
    return { ...l, points: between(a, b) }
  })
  return { frames: [...frames.values()], boxes: [...boxes.values()], links }
}

type Rect = { x: number; y: number; width: number; height: number }
/** A right-angled path joining the facing sides of two boxes. */
function between(a: Rect, b: Rect): Point[] {
  const ay = a.y + a.height / 2
  const by = b.y + b.height / 2
  if (a.x + a.width + 40 <= b.x || b.x + b.width + 40 <= a.x) {
    const right = a.x + a.width <= b.x
    const [ax, bx] = right ? [a.x + a.width, b.x] : [a.x, b.x + b.width]
    const m = (ax + bx) / 2
    return [{ x: ax, y: ay }, { x: m, y: ay }, { x: m, y: by }, { x: bx, y: by }]
  }
  const down = ay <= by
  const [x1, x2] = [a.x + a.width / 2, b.x + b.width / 2]
  const [y1, y2] = down ? [a.y + a.height, b.y] : [a.y, b.y + b.height]
  const m = (y1 + y2) / 2
  return [{ x: x1, y: y1 }, { x: x1, y: m }, { x: x2, y: m }, { x: x2, y: y2 }]
}

const r = (n: number) => Math.round(n * 10) / 10
/** Wires only: drawn on the canvas above the boxes, and in exports. */
export function linksSvg(links: BoardLink[]): string {
  return links.map(l => {
    const n = l.points.length
    const path = l.points.map((p, i) => `${i ? 'L' : 'M'}${r(p.x)} ${r(p.y)}`).join('')
    const end = l.feet ? mark(l.points[0], l.points[1], false, l.feet.optional) + mark(l.points[n - 1], l.points[n - 2], !l.feet.one, true) : ''
    const markerEnd = l.markerEnd ? ` marker-end="${l.markerEnd}"` : l.feet ? '' : ' marker-end="url(#board-arrow)"'
    const markerStart = l.markerStart ? ` marker-start="${l.markerStart}"` : ''
    const mid = l.points[Math.floor(n / 2)]
    const label = l.label && mid ? `<rect x="${r(mid.x - 32)}" y="${r(mid.y - 8)}" width="64" height="15" rx="3" fill="#fff" fill-opacity=".92"/><text x="${r(mid.x)}" y="${r(mid.y + 3)}" text-anchor="middle" font-size="9.5" fill="${l.color}">${esc(fit(l.label, 14))}</text>` : ''
    return `<g><path d="${path}" fill="none" stroke="${l.color}" stroke-width="1.3"${l.dash ? ` stroke-dasharray="${l.dash}"` : ''}${markerStart}${markerEnd}/>${end}${label}</g>`
  }).join('')
}
export const BOARD_DEFS = `<defs><marker id="board-arrow" viewBox="0 0 10 10" refX="9.5" refY="5" markerWidth="8" markerHeight="8" markerUnits="userSpaceOnUse" orient="auto"><path d="M0 1L10 5L0 9z" fill="${FLOWS.event.color}"/></marker></defs>`

export const frameLines = (f: BoardFrame) => wrapText(f.why ? `Why it's here: ${f.why}` : '', Math.max(40, Math.floor((f.width - 48) / 6.6)), 3)
export function frameSvg(f: BoardFrame): string {
  return `<rect width="${r(f.width)}" height="${r(f.height)}" rx="6" fill="#f8fafc" fill-opacity=".6" stroke="#94a3b8" stroke-width="1.4"/>` + t(24, 36, fit(f.title, Math.max(20, Math.floor((f.width - 48) / 12.5))), 22, `font-weight="700" fill="${INK}"`)
    + frameLines(f).map((l, i) => t(24, 58 + i * 16, l, 12.5, `fill="${MUTED}"`)).join('')
}

/** Workflow (optional), LLD above (optional), architecture in the middle, every schema box below: one picture of the whole board. */
export function boardSvg(architecture: string, board: Board, moved: Record<string, Spot>, lldBoard?: Board | null, workflowBoard?: Board | null): string {
  const [, aw, ah] = /width="([\d.]+)" height="([\d.]+)"/.exec(architecture)!.map(Number)
  const at = (b: { x: number; y: number }, svg: string) => `<g transform="translate(${r(b.x)} ${r(b.y)})">${svg}</g>`
  const renderSection = (src: Board) => {
    const p = placeBoard(src, moved)
    const all = [...p.frames, ...p.boxes]
    if (!all.length) return null
    const left = Math.min(...all.map(b => b.x))
    const top = Math.min(...all.map(b => b.y))
    const right = Math.max(...all.map(b => b.x + b.width))
    const bottom = Math.max(...all.map(b => b.y + b.height))
    const content = `${p.frames.map(f => at(f, frameSvg(f))).join('')}${p.boxes.map(b => at(b, b.svg)).join('')}${linksSvg(p.links)}`
    return { left, top, width: right - left, height: bottom - top, content }
  }
  const wfSec = workflowBoard?.frames.length ? renderSection(workflowBoard) : null
  const topSec = lldBoard?.frames.length ? renderSection(lldBoard) : null
  const botSec = board.frames.length ? renderSection(board) : null
  const lldY = wfSec ? 40 + wfSec.height + 80 : 40
  const archY = topSec ? lldY + topSec.height + 80 : lldY
  const botY = archY + ah + 80
  const width = Math.ceil(Math.max(aw, wfSec?.width ?? 0, topSec?.width ?? 0, botSec?.width ?? 0) + 80)
  const height = Math.ceil((botSec ? botY + botSec.height : archY + ah) + 40)
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" font-family="Inter, Roboto, Helvetica, Arial, sans-serif">${BOARD_DEFS}${topSec ? LLD_DEFS : ''}${wfSec ? WORKFLOW_DEFS : ''}<rect width="100%" height="100%" fill="#fff"/>${wfSec ? `<g transform="translate(${r(40 - wfSec.left)} ${r(40 - wfSec.top)})">${wfSec.content}</g>` : ''}${topSec ? `<g transform="translate(${r(40 - topSec.left)} ${r(lldY - topSec.top)})">${topSec.content}</g>` : ''}<g transform="translate(40 ${r(archY)})">${architecture}</g>${botSec ? `<g transform="translate(${r(40 - botSec.left)} ${r(botY - botSec.top)})">${botSec.content}</g>` : ''}</svg>`
}
