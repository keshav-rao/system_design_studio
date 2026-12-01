// The cost boxes of the white board and of its PNG. Pure markup.
import { esc } from '../diagram/shapes.ts'
import { wrapText } from '../diagram/model.ts'
import { fit, INK, MUTED, RULE, t } from '../schema/schemaSvg.ts'
import { COLORS, current, day, freshness, LEVEL, MATCH, moneyIn, type CostReport, type Currency } from './model.ts'

export const COST_W = 480
export interface CostCard { id: string; label: string; height: number; draw: (x: number, y: number) => string }

/** Left text with an amount at the right edge, or a paragraph. */
type Row = { text: string; amount?: string; strong?: boolean; muted?: boolean; color?: string; share?: number; gap?: number; link?: boolean }

function card(id: string, label: string, color: string, rows: Row[]): CostCard {
  const laid = rows.flatMap(r => {
    const lines = r.amount === undefined ? wrapText(r.text, r.strong ? 62 : 72, 4) : [fit(r.text, r.strong ? 42 : 46)]
    return lines.map((text, i): Row => ({ ...r, text, gap: i ? 0 : r.gap }))
  })
  const heights = laid.map(r => (r.share === undefined ? 18 : 30) + (r.gap ?? 0))
  const height = 34 + 12 + heights.reduce((a, b) => a + b, 0) + 10
  return {
    id, label, height,
    draw: (x, y) => {
      let ry = y + 46
      const body = laid.map((r, i) => {
        const base = ry + (r.gap ?? 0) + 13
        ry += heights[i]
        const ink = r.muted ? MUTED : INK
        const weight = r.strong ? ' font-weight="700"' : ''
        const bar = r.share === undefined ? '' : `<rect x="${x + 14}" y="${base + 5}" width="${COST_W - 28}" height="6" rx="3" fill="#eef1f4"/><rect x="${x + 14}" y="${base + 5}" width="${Math.max(2, Math.round((COST_W - 28) * r.share))}" height="6" rx="3" fill="${r.color ?? INK}"/>`
        return `<g>${t(x + 14, base, r.text, r.muted ? 11.5 : 12.5, `fill="${ink}"${weight}`)}${r.amount === undefined ? '' : `<text x="${x + COST_W - 14}" y="${base}" text-anchor="end" font-size="12.5" fill="${ink}"${weight}>${esc(r.amount)}</text>`}${bar}</g>`
      }).join('')
      return `<rect x="${x}" y="${y}" width="${COST_W}" height="${height}" fill="#fff" stroke="${color}" stroke-width="1.3"/><rect x="${x}" y="${y}" width="${COST_W}" height="34" fill="${color}"/><line x1="${x}" y1="${y + 34}" x2="${x + COST_W}" y2="${y + 34}" stroke="${RULE}"/>`
        + t(x + 14, y + 22, fit(label, 56), 13.5, 'font-weight="700" fill="#fff"') + body
    },
  }
}

export function costCards(r: CostReport, want: Currency | undefined): CostCard[] {
  const col = current(r)
  const region = r.regions.find(x => x.id === r.region)?.name ?? r.region
  if (!col) return [card('cost:total', 'Approximate cost', '#475569', [{ text: r.prices.syncing ? `Official prices for ${region} are being collected. This box fills in by itself.` : `No verified prices are stored for ${region}, so no cost is shown.` }])]
  const { of } = moneyIn(r, want)
  const fresh = freshness(r)
  const parts = col.components!
  const cards: CostCard[] = [
    card('cost:total', `Approximate monthly cost on ${col.name}`, '#14543b', [
      { text: 'Low: lighter usage', amount: of(col.low!) },
      { text: 'Medium: expected usage', amount: of(col.medium!), strong: true },
      { text: 'High: peak usage', amount: of(col.high!) },
      { text: 'Medium with one-year commitments', amount: of(col.reserved!), gap: 6 },
      { text: `${region} (${col.place}). List prices before tax.`, muted: true, gap: 8 },
      ...(fresh ? [{ text: `Prices last confirmed ${day(fresh.oldest)}${fresh.stale ? `; ${fresh.stale} out of date` : ''}.`, muted: true }] : []),
      { text: `Confidence: ${LEVEL[r.confidence!.level]}. ${r.confidence!.reasons[0]}`, muted: true },
      ...(col.complete ? [] : [{ text: `Left out, no verified price: ${parts.filter(c => c.status === 'unavailable').map(c => c.name).join(', ')}.`, muted: true, gap: 4 }]),
    ]),
    card('cost:breakdown', 'Where the money goes', '#475569', col.breakdown!.map(b => ({ text: b.category, amount: `${of(b.monthly)}  (${col.medium ? Math.round(b.monthly / col.medium * 100) : 0}%)`, share: col.medium ? b.monthly / col.medium : 0, color: COLORS[b.category] }))),
    card('cost:providers', 'Compare providers', '#1d4f8f', r.providers.flatMap((p): Row[] => p.available
      ? [{ text: `${p.name}${p.drawn ? ' (in your diagram)' : ''}`, amount: of(p.medium!), strong: p.id === r.provider, gap: 4 }, { text: `${of(p.low!)} to ${of(p.high!)}; ${p.complete ? 'every item priced' : `${p.unpriced!.length} items without a price`}`, muted: true }]
      : [{ text: p.name, amount: 'Not available', gap: 4 }, { text: p.reason ?? '', muted: true }])),
  ]
  for (const [category, color] of Object.entries(COLORS)) {
    const rows = parts.filter(c => c.category === category && c.status !== 'none')
    if (!rows.length) continue
    cards.push(card(`cost:${category}`, `${category}: ${of(rows.reduce((a, c) => a + (c.medium ?? 0), 0))} a month`, dark(color), rows.flatMap((c): Row[] => [
      { text: c.name, amount: c.status === 'priced' ? of(c.medium!) : 'Not available', strong: true, gap: 6 },
      { text: c.status === 'priced' ? `${c.what}. ${MATCH[c.match]}.` : c.what || 'No verified price.', muted: true },
      ...(c.third_party ? [{ text: `${c.third_party.name} itself has no public price API.`, muted: true }] : []),
      ...c.lines.slice(0, 2).map(l => ({ text: l.text, amount: of(l.monthly), muted: true })),
    ])))
  }
  if (r.savings.length) cards.push(card('cost:savings', 'How to make it cheaper', '#0f766e', r.savings.filter(s => s.saved !== null).slice(0, 5).flatMap((s): Row[] => [
    { text: s.title, amount: `saves ${of(s.saved!)}`, strong: true, gap: 6 }, { text: s.tradeoff, muted: true },
  ])))
  cards.push(card('cost:workload', 'Workload behind these numbers', '#475569', [
    ...r.questions.flatMap((q): Row[] => [{ text: q.question, gap: 4 }, { text: `${q.options.find(o => o.value === q.value)?.label ?? q.value}${r.answered.includes(q.id) ? '' : ' (assumed)'}`, muted: true }]),
    { text: 'Not included', strong: true, gap: 8 },
    ...r.excluded.map(x => ({ text: x, muted: true })),
  ]))
  return cards.filter(c => c.height > 56)
}

/** Headers carry white text, so every category color is taken darker. */
const dark = (hex: string) => `#${[1, 3, 5].map(i => Math.round(parseInt(hex.slice(i, i + 2), 16) * 0.62).toString(16).padStart(2, '0')).join('')}`
