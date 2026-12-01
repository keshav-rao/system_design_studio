import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { shapeOf, type DiagramNode } from '../src/diagram/model.ts'
import type { Box, Point } from '../src/diagram/layout.ts'
import { renderDiagram } from '../src/diagram/svg.ts'
import { buildSchema } from '../src/schema/schemaModel.ts'
import { contractsFor } from '../src/schema/contracts.ts'
import { boardSvg, buildBoard, placeBoard } from '../src/schema/board.ts'
import { applyEdits, cleanEdits, contentOf, newContent, type Edits } from '../src/schema/edits.ts'
import { whyConnection } from '../src/schema/why.ts'
import { buildFlows } from '../src/schema/flows.ts'
import { renderFlow } from '../src/schema/flowSvg.ts'
import { toSql } from '../src/schema/ddl.ts'
import { layoutErd, renderApis, renderErd, renderEvents, renderStores } from '../src/schema/schemaSvg.ts'
import { ARCH_TEMPLATES } from '../src/data/archTemplates.ts'

const load = (n: string) => JSON.parse(readFileSync(new URL(`./fixtures/${n}.json`, import.meta.url), 'utf8'))
const swap = (d: any, map: Record<string, string>) => ({ ...d, nodes: d.nodes.map((n: any) => ({ ...n, slug: map[n.slug] ?? n.slug, label: Object.keys(map).some(k => k === n.slug) ? n.label.replace('PostgreSQL', 'Main DB') : n.label })) })
const designs: [string, { nodes: DiagramNode[]; edges: any[]; title?: string }, string][] = [
  ['video', load('video'), 'YouTube video platform'], ['dating', load('dating'), 'tinder dating app'],
  ['video mysql', swap(load('video'), { postgresql: 'mysql' }), 'YouTube video platform'],
  ['video mongodb', swap(load('video'), { postgresql: 'mongodb' }), 'YouTube video platform'],
  ...['WhatsApp chat', 'bank', 'e-comm shop', 'sdfghj'].map(c => [`generic ${c}`, load('generic'), c] as [string, any, string]),
  ...Object.entries(ARCH_TEMPLATES).map(([n, t]) => [`template ${n}`, t, n] as [string, any, string]),
]
/** Browsers refuse SVG images that are not well-formed XML, so exports would break. */
const wellFormed = (svg: string) => {
  assert.doesNotMatch(svg, /&(?!(amp|lt|gt|quot|apos|#\d+|#x[\da-f]+);)/i, 'bare ampersand')
  const stack: string[] = []
  for (const [tag, close, name, self] of svg.matchAll(/<(\/?)([A-Za-z][\w:-]*)(?:\s+[\w:-]+="[^"<]*"|\s+[\w:-]+='[^'<]*')*\s*(\/?)>/g)) {
    if (close) assert.equal(stack.pop(), name, tag)
    else if (!self) stack.push(name)
  }
  assert.deepEqual(stack, [])
  assert.equal(svg.replace(/<\/?[A-Za-z][\w:-]*(?:\s+[\w:-]+="[^"<]*"|\s+[\w:-]+='[^'<]*')*\s*\/?>/g, '').includes('<'), false, 'stray markup')
}
const meta = { title: 'T', version: 1 }
const span = (a: number, b: number): [number, number] => [Math.min(a, b), Math.max(a, b)]
const shared = (a: [number, number], b: [number, number]) => Math.min(a[1], b[1]) - Math.max(a[0], b[0])
const segs = (p: Point[]) => p.slice(1).map((b, i) => [p[i], b] as const)
const inside = ([a, b]: readonly [Point, Point], x: Box) => shared(span(a.x, b.x), [x.x + 1, x.x + x.width - 1]) >= 0 && shared(span(a.y, b.y), [x.y + 1, x.y + x.height - 1]) >= 0
const overlap = (a: Box, b: Box) => shared([a.x, a.x + a.width], [b.x, b.x + b.width]) > 1 && shared([a.y, a.y + a.height], [b.y, b.y + b.height]) > 1

for (const [name, d, context] of designs) {
  test(`schema is consistent with the design: ${name}`, () => {
    const s = buildSchema(d.nodes, d.edges, { context })
    const pairs = new Set(d.edges.map(e => `${e.source_id}|${e.target_id}`))
    for (const t of s.tables) {
      assert.ok(pairs.has(`${t.owner}|${t.store}`), `${t.owner} does not reach ${t.store}`)
      assert.ok(t.columns.some(c => c.pk), `${t.name} has no key`)
      assert.equal(new Set(t.columns.map(c => c.name)).size, t.columns.length, t.name)
    }
    for (const r of s.relations) {
      const [a, b] = [s.tables.find(t => t.name === r.from)!, s.tables.find(t => t.name === r.to)!]
      assert.ok(a && b)
      assert.equal(a.columns.find(c => c.name === r.column)!.type, b.columns.find(c => c.pk)!.type, `${r.from}.${r.column}`)
      if (r.enforced) assert.ok(a.context === b.context && a.store === b.store)
    }
    const queue = (id: string) => shapeOf(d.nodes.find(n => n.id === id)!) === 'queue'
    for (const e of d.edges) {
      if (e.source_id === e.target_id) continue
      const band = [e.source_id, e.target_id].some(id => shapeOf(d.nodes.find(n => n.id === id)!) === 'band')
      if (band) continue
      if (queue(e.target_id) && !queue(e.source_id)) assert.ok(s.events.some(x => x.producers.includes(e.source_id)), `no event for ${e.source_id}`)
      if (queue(e.source_id) && !queue(e.target_id)) assert.ok(s.events.some(x => x.consumers.includes(e.target_id)), `nothing consumed by ${e.target_id}`)
    }
    for (const ev of s.events) {
      for (const p of ev.producers) assert.ok(pairs.has(`${p}|${ev.broker}`), `invented producer ${p}`)
      for (const c of ev.consumers) assert.ok(pairs.has(`${ev.broker}|${c}`), `invented consumer ${c}`)
      assert.ok(ev.fields.some(f => f.name === ev.key))
    }
    for (const n of d.nodes) {
      const k = shapeOf(n)
      if (['cache', 'bucket', 'warehouse'].includes(k)) assert.ok(s.stores.some(c => c.store === n.id), `${n.id} has no schema`)
      if (k === 'database') assert.ok(s.engines[n.id] ? s.tables.some(t => t.store === n.id) : s.stores.some(c => c.store === n.id), `${n.id} has no schema`)
    }
    const contracts = contractsFor(d.nodes, d.edges, s)
    assert.equal(contracts.length, d.edges.length)
    for (const c of contracts) assert.ok(c.guarantees.length && c.purpose, c.id)
  })

  test(`data model drawing: ${name}`, async () => {
    const s = buildSchema(d.nodes, d.edges, { context })
    const l = await layoutErd(s)
    const errors = new Set<string>()
    for (const e of l.edges) {
      const [a, b] = [l.tables.find(t => t.table.name === e.source)!, l.tables.find(t => t.table.name === e.target)!]
      const touches = (p: Point, x: Box) => p.x >= x.x - 1 && p.x <= x.x + x.width + 1 && p.y >= x.y - 1 && p.y <= x.y + x.height + 1
      if (!touches(e.points[0], a) || !touches(e.points.at(-1)!, b)) errors.add(`detached ${e.source}->${e.target}`)
      for (const t of l.tables) if (t !== a && t !== b && segs(e.points).some(x => inside(x, t))) errors.add(`line through ${t.table.name}`)
      for (const f of l.edges) if (e.id < f.id) for (const [p, q] of segs(e.points)) for (const [u, v] of segs(f.points)) {
        if (p.x === q.x && u.x === v.x && Math.abs(p.x - u.x) < 3 && shared(span(p.y, q.y), span(u.y, v.y)) > 1) errors.add(`shared line ${e.source}->${e.target} / ${f.source}->${f.target}`)
        if (p.y === q.y && u.y === v.y && Math.abs(p.y - u.y) < 3 && shared(span(p.x, q.x), span(u.x, v.x)) > 1) errors.add(`shared line ${e.source}->${e.target} / ${f.source}->${f.target}`)
      }
    }
    l.tables.forEach((a, i) => l.tables.slice(i + 1).forEach(b => overlap(a, b) && errors.add(`tables overlap ${a.table.name}/${b.table.name}`)))
    l.groups.forEach((a, i) => l.groups.slice(i + 1).forEach(b => overlap(a, b) && errors.add(`contexts overlap ${a.title}/${b.title}`)))
    assert.deepEqual([...errors], [])
    for (const e of l.edges) for (const i of [0, e.points.length - 1]) {
      const n = e.points[i ? i - 1 : 1]
      assert.ok(Math.hypot(n.x - e.points[i].x, n.y - e.points[i].y) >= 12, `no room for the crow's foot on ${e.source}->${e.target}`)
    }
    wellFormed(await renderDiagram(d.title ?? name, d.nodes, d.edges, 1))
    for (const svg of [await renderErd(s, d.nodes, meta), renderEvents(s, d.nodes, meta), renderApis(s, d.nodes, meta), renderStores(s, d.nodes, meta)]) {
      assert.match(svg, /^<svg .*<\/svg>$/s)
      assert.doesNotMatch(svg, /NaN|undefined|Infinity/)
      wellFormed(svg)
    }
  })
}

test('the video design has the schema an architect would expect', () => {
  const d = load('video')
  const s = buildSchema(d.nodes, d.edges)
  const names = s.tables.map(t => t.name)
  for (const t of ['accounts', 'users', 'channels', 'videos', 'upload_sessions', 'moderation_decisions', 'entitlements', 'comments', 'reactions', 'watch_history', 'community_outbox']) assert.ok(names.includes(t), t)
  assert.equal(s.tables.filter(t => t.proposed).length, 0, 'nothing is a placeholder')
  assert.equal(s.events.filter(e => e.proposed).length, 0)
  for (const e of ['VideoUploaded', 'ModerationDecided', 'VideoReady', 'CommentCreated', 'LikeCreated', 'PlaybackRecorded']) assert.ok(s.events.some(x => x.name === e), e)
  assert.equal(s.relations.find(r => r.from === 'comments' && r.column === 'video_id')!.enforced, false)
  assert.equal(s.relations.find(r => r.from === 'upload_sessions' && r.column === 'video_id')!.enforced, true)
})

test('SQL exists only for relational stores and escapes names', () => {
  const d = load('video')
  const s = buildSchema(d.nodes, d.edges)
  const sql = toSql(s, 'main_db', 'x\nDROP TABLE y')
  assert.equal(sql.match(/CREATE TABLE/g)!.length, s.tables.length)
  assert.doesNotMatch(sql, /^DROP/m)
  const m = designs.find(x => x[0] === 'video mongodb')![1]
  assert.equal(toSql(buildSchema(m.nodes, m.edges), 'main_db', 'x'), '')
})

for (const [name, d, context] of designs) test(`operation flows use real connections: ${name}`, () => {
  const s = buildSchema(d.nodes, d.edges, { context })
  const flows = buildFlows(d.nodes, d.edges, s)
  assert.ok(flows.length && flows.every(f => f.steps.length))
  for (const f of flows) {
    for (const step of f.steps) {
      const e = step.number === null ? undefined : d.edges[step.number - 1]
      if (e) assert.deepEqual([e.source_id, e.target_id], [step.from, step.to])
      else assert.ok(!d.edges.some(x => x.source_id === step.from && x.target_id === step.to), 'an existing link is called missing')
      assert.ok(step.purpose && step.footer)
      if (e) assert.ok(step.rows.length, `${f.id}: ${step.from}->${step.to} says nothing about what travels`)
    }
    const svg = renderFlow(f, d.nodes, meta)
    wellFormed(svg)
    assert.doesNotMatch(svg, /NaN|undefined/)
    // Text must stay inside its card: name and value share 356 px.
    for (const [, , a, , b] of svg.matchAll(/<text x="432" y="([\d.]+)" font-size="11.5"[^>]*>([^<]*)<\/text>(<text x="788"[^>]*>([^<]*)<\/text>)?/g))
      assert.ok(a.length * 5.7 + (b?.length ?? 0) * 5.9 < 356, `${a} | ${b}`)
  }
})

test('the video flows keep every step of the original description', () => {
  const d = load('video')
  const flows = buildFlows(d.nodes, d.edges, buildSchema(d.nodes, d.edges))
  assert.deepEqual(flows.map(f => [f.id, f.steps.length]), [['publish', 9], ['playback', 10], ['insight', 6]])
  assert.ok(flows.every(f => f.steps.every(s => s.number !== null)))
  const at = (f: number, i: number) => [flows[f].steps[i].from, flows[f].steps[i].to, flows[f].steps[i].subject]
  assert.deepEqual(at(0, 0), ['gateway', 'upload', 'POST /v1/uploads'])
  assert.deepEqual(at(0, 1), ['upload', 'client', 'Response to POST /v1/uploads'])
  assert.deepEqual(at(0, 3), ['raw_video', 'broker', 'VideoUploaded (video-uploaded.v1)'])
  assert.deepEqual(at(1, 9), ['cdn', 'client', 'Media files'])
  assert.deepEqual(at(1, 0), ['client', 'gateway', 'POST /v1/playback-sessions'])
  // Nothing sent to a viewer may claim service-to-service authentication.
  for (const f of flows) for (const s of f.steps) {
    assert.ok(s.subject, `${s.from}->${s.to} has no payload`)
    if (s.to === 'client') assert.doesNotMatch(s.footer, /Service identity/)
  }
})

test('a removed connection is shown as missing, not hidden', () => {
  const d = load('video')
  const edges = d.edges.filter((e: any) => !(e.source_id === 'client' && e.target_id === 'raw_video'))
  const flow = buildFlows(d.nodes, edges, buildSchema(d.nodes, edges))[0]
  assert.equal(flow.steps.length, 9)
  assert.deepEqual(flow.steps.filter(s => s.number === null).map(s => [s.from, s.to]), [['client', 'raw_video']])
  assert.match(renderFlow(flow, d.nodes, meta), /1 step is missing/)
})

for (const [name, d, context] of designs) test(`board: separate boxes, every connection explained: ${name}`, async () => {
  const s = buildSchema(d.nodes, d.edges, { context })
  const b = await buildBoard(d.nodes, d.edges, s)
  const errors = new Set<string>()
  const ids = b.boxes.map(x => x.id)
  assert.equal(new Set(ids).size, ids.length, 'box ids are unique')
  const p = placeBoard(b, {})
  p.frames.forEach((f, i) => p.frames.slice(i + 1).forEach(g => overlap(f, g) && errors.add(`frames overlap ${f.title}/${g.title}`)))
  const solid = p.boxes.filter(x => !x.fixed)
  for (const x of solid) {
    const f = p.frames.find(k => k.id === x.frame)!
    if (x.x < f.x || x.y < f.y + 90 || x.x + x.width > f.x + f.width || x.y + x.height > f.y + f.height) errors.add(`outside its frame: ${x.id}`)
    for (const l of p.links) if (l.from !== x.id && l.to !== x.id && segs(l.points).some(k => inside(k, x))) errors.add(`wire ${l.id} crosses ${x.id}`)
    wellFormed(`<svg>${x.svg}</svg>`)
  }
  solid.forEach((a, i) => solid.slice(i + 1).forEach(c => overlap(a, c) && errors.add(`boxes overlap ${a.id}/${c.id}`)))
  assert.deepEqual([...errors], [])
  for (const [sheet, count] of [['data', s.tables.length], ['apis', s.apis.length], ['stores', s.stores.length]] as const)
    assert.equal(solid.filter(x => x.frame === `frame:${sheet}`).length, count, sheet)
  const text = b.boxes.filter(x => x.frame === 'frame:connections').map(x => x.svg).join('')
  const numbers = [...text.matchAll(/font-weight="700" fill="#fff">(\d+)<\/text>/g)].map(m => Number(m[1])).sort((m, n) => m - n)
  assert.deepEqual(numbers, d.edges.map((_, i) => i + 1), 'each number appears exactly once')
  assert.equal(text.match(/Why: /g)!.length, d.edges.length + p.frames.length - 1)
  const svg = boardSvg(await renderDiagram('T', d.nodes, d.edges, 1), b, {})
  wellFormed(svg)
  assert.doesNotMatch(svg, /NaN|undefined/)
})

test('moving a box keeps its wires attached; moving a frame moves everything in it', async () => {
  const d = load('video')
  const b = await buildBoard(d.nodes, d.edges, buildSchema(d.nodes, d.edges))
  const on = (pt: Point, x: Box) => pt.x >= x.x - 1 && pt.x <= x.x + x.width + 1 && pt.y >= x.y - 1 && pt.y <= x.y + x.height + 1
  for (const moved of [{}, { 'data:videos': { x: 3000, y: 900 } }, { 'data:videos': { x: 10, y: 4000 } }, { 'frame:data': { x: -500, y: 77 } }, { 'frame:data': { x: 900, y: 5 }, 'data:comments': { x: 50, y: 60 } }] as Record<string, Point>[]) {
    const p = placeBoard(b, moved)
    for (const l of p.links) {
      const [x, y] = [l.from, l.to].map(id => p.boxes.find(k => k.id === id)!)
      assert.ok(on(l.points[0], x) && on(l.points.at(-1)!, y), `${l.id} detached after ${JSON.stringify(moved)}`)
    }
  }
})

test('explanations are specific, not one sentence repeated', () => {
  const d = load('video')
  const s = buildSchema(d.nodes, d.edges)
  const by = new Map<string, DiagramNode>(d.nodes.map((n: DiagramNode) => [n.id, n]))
  const why = d.edges.map((e: any) => whyConnection(e, by.get(e.source_id)!, by.get(e.target_id)!, s))
  assert.ok(why.every((w: string) => w.length > 30 && w.endsWith('.')))
  assert.ok(new Set(why).size > d.edges.length * 0.7, `${new Set(why).size} of ${why.length}`)
})

// ---- editing -------------------------------------------------------------
const video = () => { const d = load('video'); return { d, base: buildSchema(d.nodes, d.edges) } }
const drawable = async (d: any, s: any) => {
  const b = await buildBoard(d.nodes, d.edges, s)
  wellFormed(boardSvg('<svg width="1" height="1"></svg>', b, {}))
  for (const l of placeBoard(b, {}).links) assert.ok(b.boxes.some(x => x.id === l.from) && b.boxes.some(x => x.id === l.to), l.id)
  assert.equal(new Set(b.boxes.map(x => x.id)).size, b.boxes.length)
  return b
}

test('with no edits nothing changes', () => {
  const { d, base } = video()
  const s = applyEdits(base, {}, d.nodes)
  assert.deepEqual(s.tables.map(({ id: _, ...t }: any) => t), base.tables)
  assert.deepEqual(s.relations, base.relations)
  assert.equal(toSql(s, 'main_db', 'x'), toSql(base, 'main_db', 'x'))
})

test('every box can be edited and deleted', async () => {
  const { d, base } = video()
  const first = await drawable(d, applyEdits(base, {}, d.nodes))
  const s0 = applyEdits(base, {}, d.nodes)
  for (const b of first.boxes.filter(x => !x.fixed && !/:(from|to):/.test(x.id))) {
    assert.ok(contentOf(b.id, s0) || b.id.startsWith('connections:'), `${b.id} cannot be edited`)
    const after = await buildBoard(d.nodes, d.edges, applyEdits(base, { [b.id]: null }, d.nodes))
    assert.ok(!after.boxes.some(x => x.id === b.id), `${b.id} cannot be deleted`)
  }
  for (const f of first.frames) assert.ok(!(await buildBoard(d.nodes, d.edges, applyEdits(base, { [f.id]: null }, d.nodes))).frames.some(x => x.id === f.id), f.id)
})

test('edited content round-trips through every kind of box', async () => {
  const { d, base } = video()
  const s0 = applyEdits(base, {}, d.nodes)
  const ids = [...s0.tables, ...s0.events, ...s0.apis, ...s0.stores].map(x => x.id!)
  const edits = Object.fromEntries(ids.map(id => [id, contentOf(id, s0)!])) as Edits
  const s1 = applyEdits(base, JSON.parse(JSON.stringify(edits)), d.nodes)
  for (const id of ids) assert.deepEqual(contentOf(id, s1), contentOf(id, s0), id)
  assert.equal(toSql(s1, 'main_db', 'x').replace(/-- Proposed.*\n/g, ''), toSql(s0, 'main_db', 'x').replace(/-- Proposed.*\n/g, ''))
  await drawable(d, s1)
})

test('renaming a table keeps its box and everything that refers to it', async () => {
  const { d, base } = video()
  const s0 = applyEdits(base, {}, d.nodes)
  const c: any = contentOf('data:videos', s0)
  const s = applyEdits(base, { 'data:videos': { ...c, name: 'clips' } }, d.nodes)
  assert.equal(s.tables.find(t => t.id === 'data:videos')!.name, 'clips')
  assert.equal(s.relations.filter(r => r.to === 'clips').length, base.relations.filter(r => r.to === 'videos').length)
  assert.match(toSql(s, 'main_db', 'x'), /REFERENCES "video_catalog"\."clips"/)
  assert.doesNotMatch(toSql(s, 'main_db', 'x'), /"videos"/)
  await drawable(d, s)
})

test('deleting a table or its key removes references instead of breaking them', async () => {
  const { d, base } = video()
  const gone = applyEdits(base, { 'data:videos': null }, d.nodes)
  assert.ok(!gone.relations.some(r => r.to === 'videos' || r.from === 'videos'))
  await drawable(d, gone)
  const c: any = contentOf('data:videos', applyEdits(base, {}, d.nodes))
  for (const columns of [c.columns.filter((x: any) => !x.pk), []]) {
    const s = applyEdits(base, { 'data:videos': { ...c, columns } }, d.nodes)
    assert.ok(!s.relations.some(r => r.to === 'videos'))
    assert.doesNotMatch(toSql(s, 'main_db', 'x'), /PRIMARY KEY \(\)|\(\n\n?\)/)
    await drawable(d, s)
  }
})

test('new boxes of every kind can be added, shown, edited and exported', async () => {
  const { d, base } = video()
  let edits: Edits = {}
  for (const kind of ['table', 'event', 'api', 'store', 'note'] as const) {
    const c = newContent(kind, d.nodes, applyEdits(base, edits, d.nodes))
    assert.equal(typeof c, 'object', String(c))
    edits = { ...edits, [`new:${kind}`]: c as any }
  }
  const s = applyEdits(base, edits, d.nodes)
  const b = await drawable(d, s)
  for (const kind of ['table', 'event', 'api', 'store', 'note']) { assert.ok(b.boxes.some(x => x.id === `new:${kind}`), kind); assert.ok(contentOf(`new:${kind}`, s), kind) }
  assert.match(toSql(s, 'main_db', 'x'), /"new_table"/)
  assert.equal(newContent('table', [], applyEdits(buildSchema([], []), {}, [])).constructor, String)
})

test('reasons and sheet titles written by a person are used everywhere', async () => {
  const { d } = video()
  const edges = d.edges.map((e: any, i: number) => ({ ...e, id: `c${i}` }))
  const base = buildSchema(d.nodes, edges)
  const s = applyEdits(base, { 'why:c4': { kind: 'why', text: 'Because I said so.' }, 'frame:data': { kind: 'frame', title: 'My tables', why: 'For us' } }, d.nodes)
  const by = new Map<string, DiagramNode>(d.nodes.map((n: DiagramNode) => [n.id, n]))
  assert.equal(whyConnection(edges[4], by.get(edges[4].source_id)!, by.get(edges[4].target_id)!, s), 'Because I said so.')
  const b = await drawable({ nodes: d.nodes, edges }, s)
  assert.equal(b.frames.find(f => f.id === 'frame:data')!.title, 'My tables')
})

test('hostile or broken saved edits cannot break the board or inject SQL', async () => {
  const { d, base } = video()
  const evil: any = {
    'data:videos': { kind: 'table', name: 'x"; DROP TABLE users; --', context: 'a|b"; DROP', owner: 'ghost', store: 'ghost', columns: [{ name: 'id', native: 'uuid); DROP TABLE y; --', pk: true }, { name: 'id' }, { name: '<script>', native: 5 }, null, { name: 'o', native: 'text', options: ["'); DROP TABLE z; --"] }] },
    'data:users': 'nonsense', 'data:channels': { kind: 'nope' }, 'apis:upload': { kind: 'api', endpoints: [{ method: 'EVIL', path: '<img>' }, null] },
    'events:broker:VideoReady': { kind: 'event', name: '', broker: 'ghost', producers: ['ghost', 7], consumers: 'x', fields: [{ name: 'event_id', native: 'x' }] },
    'stores:redis:Key space': { kind: 'store', title: 9, rows: [[1, 2], 'x', ['<b>', '&', '"']] }, 'new:t': { kind: 'table', owner: 'ghost', store: 'ghost' }, 'new:n': { kind: 'note', title: '<x>', text: 'a\u0000b\nc' },
  }
  const s = applyEdits(base, evil, d.nodes)
  await drawable(d, s)
  const sql = toSql(s, 'main_db', 'x')
  // Outside quotes and comments, nothing of the attack remains.
  assert.doesNotMatch(sql.replace(/'(?:[^']|'')*'/g, "''").replace(/"[^"]*"/g, '""').replace(/--.*$/gm, ''), /DROP/i)
  for (const svg of [await renderErd(s, d.nodes, meta), renderEvents(s, d.nodes, meta), renderApis(s, d.nodes, meta), renderStores(s, d.nodes, meta)]) wellFormed(svg)
  for (const bad of [null, 5, 'x', [], { a: undefined }]) assert.deepEqual(cleanEdits(bad), {})
})
