// Draws one operation flow in the same style as the event contracts sheet:
// who sends, what travels, who receives; one row per step.
import { esc } from '../diagram/shapes.ts'
import { FLOWS, wrapText, type DiagramNode, type Flow } from '../diagram/model.ts'
import type { OperationFlow } from './flows.ts'
import { CHIP_H, CHIP_W, chip, fit, INK, MONO, MUTED, RULE, sheet, t, type SheetMeta } from './schemaSvg.ts'

const W = 1220
const FROM = 40
const CARD = 420
const CARD_W = 380
const TO = W - 40 - CHIP_W
const MISSING = '#b91c1c'

export function renderFlow(flow: OperationFlow, nodes: DiagramNode[], meta: SheetMeta): string {
  const byId = new Map(nodes.map(n => [n.id, n]))
  const used = new Set<Flow>()
  let body = t(40, 44, flow.title, 20, `font-weight="700" fill="${INK}"`)
    + (['From', 'What travels', 'To'] as const).map((s, i) => t([FROM, CARD, TO][i], 78, s, 12, `font-weight="700" fill="${MUTED}"`)).join('')
  let y = 96
  flow.steps.forEach((s, i) => {
    const color = s.number === null ? MISSING : FLOWS[s.flow].color
    const marker = s.number === null ? 'missing' : s.flow
    if (s.number !== null) used.add(s.flow)
    const dash = s.number === null ? ' stroke-dasharray="3 4"' : s.flow === 'event' ? ' stroke-dasharray="5 3"' : ''
    const title = wrapText(s.purpose, 38, 2)
    const head = 12 + title.length * 17
    const sub = [s.subject, s.number ? `Connection ${s.number}` : ''].filter(Boolean).join(' · ')
    const height = head + (sub ? 28 : 8) + s.rows.length * 18 + (s.rows.length ? 10 : 0) + 28
    const mid = y + height / 2
    const line = (x1: number, x2: number) => `<path d="M${x1} ${mid}H${x2}" fill="none" stroke="${color}" stroke-width="1.4"${dash} marker-end="url(#flow-${marker})"/>`
    const rowsTop = y + head + (sub ? 28 : 8)
    body += `<g data-edge="step${i}" data-s="${esc(s.from)}" data-t="${esc(s.to)}">`
      + chip(FROM, mid - CHIP_H / 2, byId.get(s.from)!, '#fff4e5') + line(FROM + CHIP_W, CARD) + line(CARD + CARD_W, TO) + chip(TO, mid - CHIP_H / 2, byId.get(s.to)!, '#eef5fc')
      + `<rect x="${CARD}" y="${y}" width="${CARD_W}" height="${height}" fill="#fff" stroke="${color}" stroke-width="1.3"${s.number === null ? ' stroke-dasharray="6 3"' : ''}/><rect x="${CARD}" y="${y}" width="${CARD_W}" height="${head}" fill="${color}"/>`
      + `<circle cx="${CARD + 22}" cy="${y + head / 2}" r="11" fill="#fff"/><text x="${CARD + 22}" y="${y + head / 2 + 4}" text-anchor="middle" font-size="11.5" font-weight="700" fill="${color}">${i + 1}</text>`
      + title.map((l, k) => t(CARD + 42, y + 19 + k * 17, l, 13, 'font-weight="700" fill="#fff"')).join('')
      + `<text x="${CARD + CARD_W - 12}" y="${y + head / 2 + 4}" text-anchor="end" font-size="10.5" font-family="${MONO}" fill="#fff">${esc(s.tag)}</text>`
      + (sub ? t(CARD + 12, y + head + 18, fit(sub, 66), 10, `fill="${MUTED}"`) + `<line x1="${CARD}" y1="${y + head + 27}" x2="${CARD + CARD_W}" y2="${y + head + 27}" stroke="${RULE}"/>` : '')
      + s.rows.map(([a, b], k) => {
        // Long values share the row with long names; shorten whichever would collide.
        const name = fit(a, b ? 40 : 58)
        return t(CARD + 12, rowsTop + 17 + k * 18, name, 11.5, `fill="${INK}"`)
          + (b ? `<text x="${CARD + CARD_W - 12}" y="${rowsTop + 17 + k * 18}" text-anchor="end" font-size="10.5" font-family="${MONO}" fill="${MUTED}">${esc(fit(b, Math.max(8, Math.floor((348 - name.length * 5.7) / 5.9))))}</text>` : '')
      }).join('')
      + `<rect x="${CARD + 1}" y="${y + height - 27}" width="${CARD_W - 2}" height="26" fill="${color}" fill-opacity=".07"/>` + t(CARD + 12, y + height - 10, fit(s.footer, 66), 10.5, `fill="${INK}"`)
      + `<title>${esc(`Step ${i + 1}: ${s.purpose}`)}</title></g>`
    y += height + 30
  })
  if (!flow.steps.length) body += t(40, 120, 'This design has no connections to show.', 13, `fill="${MUTED}"`)
  const colors: [string, string][] = [...(Object.keys(FLOWS) as Flow[]).map(f => [f, FLOWS[f].color] as [string, string]), ['missing', MISSING]]
  const defs = `<defs>${colors.map(([id, c]) => `<marker id="flow-${id}" viewBox="0 0 10 10" refX="9.5" refY="5" markerWidth="8" markerHeight="8" markerUnits="userSpaceOnUse" orient="auto"><path d="M0 1L10 5L0 9z" fill="${c}"/></marker>`).join('')}</defs>`
  const legend = [...used].map((f, i) => `<rect x="${40 + i * 165}" y="${y}" width="12" height="12" fill="${FLOWS[f].color}"/>${t(58 + i * 165, y + 10.5, FLOWS[f].name, 11, `fill="${MUTED}"`)}`).join('')
  const gaps = flow.steps.filter(s => s.number === null).length
  return sheet(W, Math.max(y + 20, 190), defs + body + legend, 'Operation flow', meta,
    [flow.note, ...(gaps ? [`${gaps} step${gaps > 1 ? 's are' : ' is'} missing from this design and drawn in red.`] : [])])
}
