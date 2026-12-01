// What the cost engine returns, what the reader chose, and how money is written. No React here.
export type ProviderId = 'aws' | 'azure' | 'gcp'
export type Currency = 'INR' | 'USD'

export interface CostLine { resource: string; text: string; quantity: number; unit: string; unit_price: number; monthly: number; reserved: number; sku: string; service: string; description: string; source: string; retrieved_at: string; stale: boolean }
export interface CostComponent {
  id: string; name: string; category: string; kind: string; extra: boolean
  status: 'priced' | 'unavailable' | 'none'; what: string; match: 'native' | 'managed' | 'self-hosted' | 'equivalent'; note: string
  low: number | null; medium: number | null; high: number | null; reserved: number | null
  missing: string[]; third_party: { name: string; url: string } | null; lines: CostLine[]
}
export interface CostProvider {
  id: ProviderId; name: string; available: boolean; drawn: boolean; reason?: string; place?: string
  low?: number; medium?: number; high?: number; reserved?: number; complete?: boolean; unpriced?: string[]
  breakdown?: { category: string; monthly: number }[]; components?: CostComponent[]
}
export interface CostQuestion { id: string; question: string; value: string | number; options: { value: string | number; label: string; monthly: number }[]; swing: number }
export interface PriceStatus {
  syncing: boolean; enabled: boolean; progress: number; jobs: number
  sources: { id: string; name: string; configured: boolean; services: number; ok: number; updated_at: string | null; checked_at: string | null; problems: { service: string; status: string; message: string }[] }[]
  unavailable: { name: string; url: string }[]
}
export interface CostReport {
  region: string; provider: ProviderId | null; providers: CostProvider[]; answered: string[]
  questions: CostQuestion[]; assumptions: string[]; excluded: string[]
  savings: { title: string; change: string; tradeoff: string; monthly: number | null; saved: number | null; percent: number | null }[]
  confidence: { level: 'low' | 'medium' | 'good'; reasons: string[]; priced: number; billable: number; stale: number; missing: string[] } | null
  fx: { INR?: { rate: number; source: string; description: string; retrieved_at: string; stale: boolean } }
  regions: { id: string; name: string }[]; prices: PriceStatus; workload: Record<string, string | number>
}

/** Saved with a canvas, or in this browser for a generated design. */
export interface CostSettings {
  region?: string; provider?: ProviderId; currency?: Currency; workload?: Record<string, string | number>
  /** What the design itself says, used until the reader answers. */
  users?: number; availability?: number
}
const REGIONS = ['mumbai', 'singapore', 'virginia', 'ireland', 'frankfurt', 'sydney']
const ANSWERS: Record<string, (string | number)[]> = {
  mau: [1e3, 1e4, 1e5, 1e6, 1e7, 1e8], activity: ['light', 'typical', 'heavy'], hours: ['always', 'half', 'business'],
  redundancy: ['multi', 'single'], watch_hours: [1, 5, 20], upload_hours: [10, 100, 1000, 10000],
}
/** Accepts stored or imported data of any shape and keeps only what the engine understands. */
export function cleanSettings(value: unknown): CostSettings {
  const v = (value && typeof value === 'object' ? value : {}) as Record<string, unknown>
  const given = (v.workload && typeof v.workload === 'object' ? v.workload : {}) as Record<string, unknown>
  const workload = Object.fromEntries(Object.entries(given).filter(([k, x]) => Object.prototype.hasOwnProperty.call(ANSWERS, k) && ANSWERS[k].includes(x as string))) as Record<string, string | number>
  return {
    ...(REGIONS.includes(String(v.region)) ? { region: String(v.region) } : {}),
    ...(['aws', 'azure', 'gcp'].includes(String(v.provider)) ? { provider: v.provider as ProviderId } : {}),
    ...(v.currency === 'USD' || v.currency === 'INR' ? { currency: v.currency } : {}),
    ...(Object.keys(workload).length ? { workload } : {}),
    ...(Number.isFinite(v.users) && Number(v.users) >= 0 ? { users: Math.round(Number(v.users)) } : {}),
    ...(Number.isFinite(v.availability) ? { availability: Number(v.availability) } : {}),
  }
}

export const requestBody = (nodes: { id: string; slug: string; label?: string | null; category?: string | string[]; layer?: string; config?: unknown }[], s: CostSettings) => ({
  nodes: nodes.map(n => ({ id: n.id, slug: n.slug.slice(0, 200), label: (n.label ?? '').slice(0, 300), category: (Array.isArray(n.category) ? n.category[0] : n.category) ?? '', layer: n.layer ?? '', config: n.config ?? {} })),
  region: s.region ?? 'mumbai', provider: s.provider ?? null, workload: s.workload ?? {},
  expected_users: s.users ?? null, availability_target: s.availability ?? null,
})

/** Rupees unless dollars were asked for, or no exchange rate is known. */
export function moneyIn(report: Pick<CostReport, 'fx'>, want: Currency | undefined): { code: Currency; of: (usd: number) => string } {
  const rate = report.fx.INR?.rate
  return want === 'USD' || !rate ? { code: 'USD', of: n => written(n, '$', false) } : { code: 'INR', of: n => written(n * rate, '₹', true) }
}
/** Three significant figures: an estimate must not look exact. */
function written(n: number, sign: string, indian: boolean): string {
  const steps: [number, string][] = indian ? [[1e7, ' crore'], [1e5, ' lakh'], [1e3, 'K']] : [[1e9, 'B'], [1e6, 'M'], [1e3, 'K']]
  if (n > 0 && n < 0.01) return `<${sign}0.01`
  if (n < 10) return `${sign}${n === 0 ? '0' : n.toFixed(2)}`
  for (const [size, word] of steps) {
    // 999.6K would round to "1,000K"; show it in the larger unit instead.
    if (n >= size * 0.9995) { const v = n / size; return `${sign}${v >= 999.5 ? Math.round(v).toLocaleString('en-IN') : Number(v.toPrecision(3))}${word}` }
  }
  return `${sign}${Number(n.toPrecision(3))}`
}

export const current = (r: CostReport) => r.providers.find(p => p.id === r.provider && p.available)
export const MATCH: Record<CostComponent['match'], string> = { native: 'As drawn', managed: 'Managed service', 'self-hosted': 'Run on machines', equivalent: 'Nearest equivalent' }
export const LEVEL = { low: 'Low', medium: 'Medium', good: 'Good' }
export const COLORS: Record<string, string> = { Compute: '#3987e5', Database: '#199e70', Storage: '#c98500', 'CDN & Network': '#d55181', Other: '#9085e9' }
export const day = (iso: string) => new Date(iso).toLocaleString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })

/** The oldest price in use: the whole estimate is only as fresh as that. */
export function freshness(r: CostReport): { oldest: string; stale: number } | null {
  const lines = (current(r)?.components ?? []).filter(c => c.status === 'priced').flatMap(c => c.lines)
  if (!lines.length) return null
  return { oldest: lines.map(l => l.retrieved_at).reduce((a, b) => (a < b ? a : b)), stale: lines.filter(l => l.stale).length }
}
