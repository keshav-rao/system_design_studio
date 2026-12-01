// Run with: npm test. Each rule here is a readability defect that must not return.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { layoutDiagram, type Box, type Point } from '../src/diagram/layout.ts'
import { LANES, laneOf, shapeOf, type DiagramNode } from '../src/diagram/model.ts'
import { hostLogo, iconsFor, techLogo } from '../src/diagram/icons.ts'
import { assetBox, isAsset } from '../src/diagram/assets.ts'
import { renderDiagram } from '../src/diagram/svg.ts'
import { ICONS } from '../src/diagram/icons.gen.ts'
import { shapeSvg, nodeSize } from '../src/diagram/shapes.ts'
import { ARCH_TEMPLATES } from '../src/data/archTemplates.ts'

const load = (name: string) => JSON.parse(readFileSync(new URL(`./fixtures/${name}.json`, import.meta.url), 'utf8'))
const designs: [string, { nodes: DiagramNode[]; edges: any[] }][] = [
  ...['video', 'dating', 'generic'].map(n => [n, load(n)] as [string, any]),
  ...Object.entries(ARCH_TEMPLATES).map(([n, t]) => [`template ${n}`, t] as [string, any]),
]
const segs = (points: Point[]) => points.slice(1).map((b, i) => [points[i], b] as const)
const span = (a: number, b: number): [number, number] => [Math.min(a, b), Math.max(a, b)]
const shared = (a: [number, number], b: [number, number]) => Math.min(a[1], b[1]) - Math.max(a[0], b[0])
const hits = ([a, b]: readonly [Point, Point], box: Box, pad = 1) => {
  const [x0, x1] = span(a.x, b.x)
  const [y0, y1] = span(a.y, b.y)
  return x1 > box.x + pad && x0 < box.x + box.width - pad && y1 > box.y + pad && y0 < box.y + box.height - pad
}
const overlap = (a: Box, b: Box) => shared([a.x, a.x + a.width], [b.x, b.x + b.width]) > 1 && shared([a.y, a.y + a.height], [b.y, b.y + b.height]) > 1

for (const mergePairs of [true, false]) for (const [name, d] of designs) {
  test(`${name}${mergePairs ? '' : ' (canvas)'}`, async () => {
    const l = await layoutDiagram(d.nodes, d.edges, { mergePairs })
    const errors: string[] = []
    for (const e of l.edges) {
      for (const [a, b] of segs(e.points)) {
        if (Math.abs(a.x - b.x) > 0.01 && Math.abs(a.y - b.y) > 0.01) errors.push(`diagonal: ${e.title}`)
      }
      if (!e.label?.lines.length) errors.push(`no label: ${e.title}`)
      for (const n of l.nodes) {
        if (n.node.id === e.source || n.node.id === e.target) continue
        if (segs(e.points).some(s => hits(s, n))) errors.push(`wire through ${n.node.id}: ${e.title}`)
      }
      for (const f of l.edges) {
        if (f === e) continue
        if (e.label && segs(f.points).some(s => hits(s, e.label!, 2))) errors.push(`wire through label: ${f.title} / ${e.title}`)
        if (e.id >= f.id) continue
        if (e.label && f.label && overlap(e.label, f.label)) errors.push(`labels overlap: ${e.title} / ${f.title}`)
        for (const [a, b] of segs(e.points)) for (const [c, g] of segs(f.points)) {
          const v = a.x === b.x && c.x === g.x && Math.abs(a.x - c.x) < 4 && shared(span(a.y, b.y), span(c.y, g.y)) > 1
          const h = a.y === b.y && c.y === g.y && Math.abs(a.y - c.y) < 4 && shared(span(a.x, b.x), span(c.x, g.x)) > 1
          if (v || h) errors.push(`shared trunk: ${e.title} / ${f.title}`)
        }
      }
    }
    l.nodes.forEach((a, i) => l.nodes.slice(i + 1).forEach(b => overlap(a, b) && errors.push(`nodes overlap ${a.node.id}/${b.node.id}`)))
    l.lanes.slice(1).forEach((b, i) => b.x < l.lanes[i].x + l.lanes[i].width && errors.push(`lanes overlap: ${b.title}`))
    const pairs = new Set(d.edges.map(e => [e.source_id, e.target_id].sort().join('|')))
    for (const e of l.edges) if (!pairs.has([e.source, e.target].sort().join('|'))) errors.push(`invented edge ${e.title}`)
    if (!mergePairs) assert.equal(l.edges.length + l.bandEdgeIds.length, d.edges.length, 'every connection is accounted for')
    assert.deepEqual([...new Set(errors)], [])
  })
}

test('components land in the reviewed swimlanes', () => {
  const lane = (id: string) => LANES[laneOf(load('video').nodes.find((n: DiagramNode) => n.id === id))]
  for (const id of ['cdn', 'gateway', 'websocket']) assert.equal(lane(id), 'Edge & Gateways', id)
  for (const id of ['upload', 'watch', 'search', 'social', 'user', 'auth', 'play', 'drm']) assert.equal(lane(id), 'Core Microservices', id)
  for (const id of ['broker', 'transcode', 'recommend', 'analytics', 'notification']) assert.equal(lane(id), 'Async & Workers', id)
  for (const id of ['raw_video', 'transcoded_video', 'main_db', 'redis', 'search_index', 'olap', 'push']) assert.equal(lane(id), 'Data & External', id)
})

test('video data flow directions', async () => {
  const d = load('video')
  const l = await layoutDiagram(d.nodes, d.edges)
  const has = (s: string, t: string) => l.edges.some(e => e.source === s && e.target === t)
  assert.ok(has('raw_video', 'transcode') && !has('transcode', 'raw_video'), 'transcoder reads raw video')
  assert.ok(has('packaging', 'transcoded_video'), 'packaged renditions are written out')
  assert.ok(has('notification', 'push'), 'push is fed by notification service')
})

test('workers stay workers when the catalog files them under the async layer', () => {
  const nodes: DiagramNode[] = load('video').nodes
  for (const id of ['transcode', 'packaging', 'thumbnail']) {
    const n = nodes.find(x => x.id === id)!
    assert.equal(shapeOf({ ...n, layer: 'async', category: 'queue' }), 'worker', id)
  }
})

test('logos and device icons match the component', () => {
  const n = (slug: string, label = slug, extra: Partial<DiagramNode> = {}): DiagramNode => ({ id: 'x', slug, label, ...extra })
  assert.deepEqual(iconsFor(n('mobile-web-client', 'Mobile App / Web App / TV')), ['laptop', 'smartphone', 'tv'])
  assert.deepEqual(iconsFor(n('web-client', 'Web Client')), ['laptop'])
  assert.deepEqual(iconsFor(n('mobile-app', 'Mobile App')), ['smartphone'])
  const logos = {
    'apache-kafka': 'kafka', rabbitmq: 'rabbitmq', postgresql: 'postgresql', mysql: 'mysql', mongodb: 'mongodb', 'redis-cache': 'redis',
    'aws-s3': 'awss3', 'azure-blob-storage': 'azure', 'google-cloud-storage': 'gcp', vercel: 'vercel', 'render-static-site': 'render', 'kong-api-gateway': 'kong',
  }
  for (const [slug, logo] of Object.entries(logos)) assert.equal(techLogo(n(slug)), logo)
  assert.equal(techLogo(n('primary-db', 'Relational Database', { layer: 'data' })), 'mysql')
  assert.equal(techLogo(n('mongodb', 'Catalog')), 'mongodb')
  assert.equal(hostLogo(n('go-microservice', 'x', { config: { hosting: 'AWS ECS (containers)' } })), 'awsecs')
})

test('every icon exists, is self-contained, and every component draws one', () => {
  for (const [key, { body }] of Object.entries(ICONS)) {
    assert.doesNotMatch(body, /https?:|<image|<script|\son\w+=/i, key)
    for (const [, ref] of body.matchAll(/url\(#([^)]+)\)/g)) assert.ok(body.includes(`id="${ref}"`), `${key} -> ${ref}`)
  }
  for (const [name, d] of designs) for (const node of d.nodes) {
    for (const key of iconsFor(node)) assert.ok(ICONS[key], `${name}: ${key}`)
    const kind = shapeOf(node)
    const { width, height } = nodeSize(kind)
    const svg = shapeSvg(node, kind, width, height)
    assert.match(svg, /data-icon=/, `${name}: ${node.id}`)
  }
})

test('shape library: every indexed file exists and is inert, self-contained SVG', () => {
  const root = new URL('../public/shapes/', import.meta.url)
  const index = JSON.parse(readFileSync(new URL('index.json', root), 'utf8')) as { id: string; shapes: [string, string, number, number][] }[]
  const slugs = new Set<string>()
  for (const lib of index) for (const [id, name, w, h] of lib.shapes) {
    const slug = `shape:${lib.id}/${id}`
    assert.ok(isAsset(slug), slug)
    assert.ok(name && w > 0 && h > 0 && !slugs.has(slug), slug)
    slugs.add(slug)
    const svg = readFileSync(new URL(`${lib.id}/${id}.svg`, root), 'utf8')
    assert.ok(svg.startsWith('<svg'), slug)
    assert.doesNotMatch(svg, /<(script|foreignObject|iframe|animate|set|a)\b|\son\w+\s*=|javascript:|@import|(?:href|src)="(?!data:image\/|#)|light-dark\(|var\(--(?!mx-)/i, slug)
  }
  assert.ok(slugs.size > 5000)
  assert.equal(isAsset('shape:../../secret'), false)
  assert.equal(isAsset('shape:a/b"onload=x'), false)
})

test('shapes lay out, keep their proportions and export inline', async () => {
  const index = JSON.parse(readFileSync(new URL('../public/shapes/index.json', import.meta.url), 'utf8'))
  const pick = (lib: string, i: number) => { const l = index.find((x: any) => x.id === lib); const s = l.shapes[i]; return { slug: `shape:${l.id}/${s[0]}`, label: s[1], config: { shapeWidth: s[2], shapeHeight: s[3] } } }
  const nodes: DiagramNode[] = [['a', 'aws', 300], ['b', 'cisco-19', 4], ['c', 'bpmn', 9], ['d', 'kubernetes', 5]].map(([id, lib, i]) => ({ id: id as string, ...pick(lib as string, i as number) }))
  const edges = [['a', 'b'], ['b', 'c'], ['c', 'd'], ['d', 'a']].map(([source_id, target_id]) => ({ source_id, target_id, label: 'Link' }))
  const l = await layoutDiagram(nodes, edges)
  assert.equal(l.edges.length, 4)
  for (const n of l.nodes) {
    const box = assetBox(n.node)
    const want = (n.node.config!.shapeWidth as number) / (n.node.config!.shapeHeight as number)
    assert.ok(Math.abs(box.width / box.height - want) < 0.05 * want + 0.02)
    assert.ok(n.width >= box.width && n.height >= box.height)
  }
  const original = globalThis.fetch
  globalThis.fetch = (async (u: string) => new Response(readFileSync(new URL(`../public${u}`, import.meta.url), 'utf8'))) as typeof fetch
  try {
    const svg = await renderDiagram('t', nodes, edges)
    assert.equal(svg.match(/href="data:image\/svg\+xml;base64,/g)?.length, 4)
    assert.doesNotMatch(svg, /href="\/shapes/)
    globalThis.fetch = (async () => new Response('<!doctype html>')) as typeof fetch
    await assert.rejects(renderDiagram('t', [{ id: 'x', slug: 'shape:aws/nope' }], []), /Shape not found/)
  } finally { globalThis.fetch = original }
})
