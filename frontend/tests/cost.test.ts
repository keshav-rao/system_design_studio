import assert from 'node:assert/strict'
import { test } from 'node:test'
import { costCards } from '../src/cost/costCards.ts'
import { cleanSettings, moneyIn, requestBody, type CostReport } from '../src/cost/model.ts'
import { blankDiagram, fingerprint, fromDocument } from '../src/project/canvasDocument.ts'
import { buildBoard } from '../src/schema/board.ts'
import { buildSchema } from '../src/schema/schemaModel.ts'
import { applyEdits } from '../src/schema/edits.ts'

const line = { resource: 'r', text: '2 x small <server>', quantity: 1460, unit: 'hour', unit_price: 0.1, monthly: 146, reserved: 90, sku: 'S', service: 'RDS', description: 'd', source: 'https://example.test', retrieved_at: '2026-12-01T10:00:00+00:00', stale: false }
const part = { id: 'db', name: 'Main "DB" & <b>', category: 'Database', kind: 'postgres', extra: false, status: 'priced' as const, what: 'Amazon RDS', match: 'managed' as const, note: '', low: 100, medium: 146, high: 200, reserved: 90, missing: [], third_party: null, lines: [line] }
const report = (): CostReport => ({
  region: 'mumbai', provider: 'aws', answered: [], assumptions: ['A'], excluded: ['Taxes'], workload: {},
  providers: [
    { id: 'aws', name: 'AWS', available: true, drawn: true, place: 'ap-south-1', low: 100, medium: 146, high: 200, reserved: 90, complete: false, unpriced: ['cdn'], breakdown: ['Compute', 'Database', 'Storage', 'CDN & Network', 'Other'].map(category => ({ category, monthly: category === 'Database' ? 146 : 0 })), components: [part, { ...part, id: 'cdn', name: 'CDN', category: 'CDN & Network', status: 'unavailable', low: null, medium: null, high: null, reserved: null, lines: [], missing: ['cdn.gb'] }] },
    { id: 'gcp', name: 'Google Cloud', available: false, drawn: false, reason: 'Needs a key.' },
  ],
  questions: [{ id: 'mau', question: 'How many users?', value: 1000, options: [{ value: 1000, label: '1,000', monthly: 146 }], swing: 2 }],
  savings: [{ title: 'Commit', change: 'c', tradeoff: 't', monthly: 90, saved: 56, percent: 38 }],
  confidence: { level: 'low', reasons: ['1 of 2 priced.'], priced: 1, billable: 2, stale: 0, missing: [] },
  fx: { INR: { rate: 92.5, source: 's', description: 'd', retrieved_at: '2026-12-01T10:00:00+00:00', stale: false } },
  regions: [{ id: 'mumbai', name: 'Mumbai / India' }], prices: { syncing: false, enabled: true, progress: 1, jobs: 1, sources: [], unavailable: [] },
})
const nodes = [{ id: 'app', slug: 'go-microservice', category: 'compute', layer: 'application', label: 'Order Service' }, { id: 'db', slug: 'postgresql', category: 'database', layer: 'data', label: 'PostgreSQL' }]
const edges = [{ id: 'e', source_id: 'app', target_id: 'db', label: 'Writes orders', protocol: 'SQL' }]

test('money is written in rupees and never looks exact', () => {
  const inr = moneyIn(report(), undefined)
  assert.equal(inr.code, 'INR')
  assert.deepEqual([0, 1, 100, 12345, 1e6].map(inr.of), ['₹0', '₹92.5', '₹9.25K', '₹11.4 lakh', '₹9.25 crore'])
  const usd = moneyIn(report(), 'USD')
  assert.deepEqual([0.001, 5.5, 999.6, 123456, 999_700].map(usd.of), ['<$0.01', '$5.50', '$1K', '$123K', '$1M'])
  assert.equal(moneyIn({ fx: {} }, 'INR').code, 'USD', 'no exchange rate means dollars, not a guess')
})

test('the board gets a cost sheet whose boxes fit inside it and can be deleted', async () => {
  const schema = buildSchema(nodes, edges, { context: 'shop' })
  const before = await buildBoard(nodes, edges, schema)
  assert.ok(!before.frames.some(f => f.id === 'frame:cost'))
  const board = await buildBoard(nodes, edges, schema, { report: report() })
  const frame = board.frames.find(f => f.id === 'frame:cost')!
  const boxes = board.boxes.filter(b => b.frame === 'frame:cost')
  assert.ok(boxes.length >= 5)
  for (const b of boxes) {
    assert.ok(b.x >= 0 && b.x + b.width <= frame.width && b.y + b.height <= frame.height, b.id)
    for (const c of boxes) if (c !== b) assert.ok(b.x + b.width <= c.x || c.x + c.width <= b.x || b.y + b.height <= c.y || c.y + c.height <= b.y, `${b.id} overlaps ${c.id}`)
    assert.ok(!b.svg.includes('<b>') && !b.svg.includes('<server>'), 'names are escaped')
    assert.ok(!/NaN|undefined|null/.test(b.svg), b.id)
  }
  const text = boxes.map(b => b.svg).join('')
  assert.ok(text.includes('₹13.5K') && text.includes('Not available') && text.includes('no verified price: CDN'))
  const less = await buildBoard(nodes, edges, applyEdits(schema, { 'cost:total': null }, nodes), { report: report() })
  assert.ok(!less.boxes.some(b => b.id === 'cost:total'))
  const none = await buildBoard(nodes, edges, applyEdits(schema, { 'frame:cost': null }, nodes), { report: report() })
  assert.ok(!none.frames.some(f => f.id === 'frame:cost'))
})

test('without prices the board says so and shows no amount', () => {
  const empty = { ...report(), provider: null, providers: [], confidence: null }
  const svg = costCards(empty, 'INR').map(c => c.draw(0, 0)).join('')
  assert.ok(/no cost is shown/.test(svg) && !/₹|\$/.test(svg))
})

test('saved cost choices survive, and broken ones are dropped', () => {
  const doc = (cost: unknown) => fromDocument({ nodes: [], edges: [], view: { cost } }).view.cost
  assert.deepEqual(doc({ region: 'sydney', provider: 'azure', currency: 'USD', workload: { mau: 1000, hours: 'half' }, users: 5, availability: 99.9 }), { region: 'sydney', provider: 'azure', currency: 'USD', workload: { mau: 1000, hours: 'half' }, users: 5, availability: 99.9 })
  for (const bad of [null, 7, 'x', [], { region: 'moon', provider: 'oracle', currency: 'BTC', workload: { mau: 3, constructor: 'x', hours: ['half'] }, users: -1, availability: 'x' }]) assert.equal(doc(bad), undefined)
  assert.deepEqual(cleanSettings({ workload: [] }), {})
})

test('choosing a workload is an edit; what the design says is not', () => {
  const d = { ...blankDiagram(), name: 'a' }
  assert.equal(fingerprint({ ...d, view: { cost: { users: 1e6, availability: 99 } } }), fingerprint(d))
  assert.notEqual(fingerprint({ ...d, view: { cost: { region: 'sydney' } } }), fingerprint(d))
})

test('only what the engine needs is sent', () => {
  const body = requestBody([{ id: 'a', slug: 's', label: null, category: ['database', 'x'], layer: 'data' }], { users: 10 })
  assert.deepEqual(body.nodes, [{ id: 'a', slug: 's', label: '', category: 'database', layer: 'data', config: {} }])
  assert.equal(body.expected_users, 10)
})
