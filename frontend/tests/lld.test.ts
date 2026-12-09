import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { ARCH_TEMPLATES } from '../src/data/archTemplates.ts'
import type { DiagramEdge, DiagramNode } from '../src/diagram/model.ts'
import { renderDiagram, renderHtmlReport } from '../src/diagram/svg.ts'
import { buildLldBoard } from '../src/lld/lldBoard.ts'
import { buildLldModel } from '../src/lld/lldModel.ts'
import { renderLldDiagram } from '../src/lld/lldSvg.ts'
import { boardSvg, buildBoard } from '../src/schema/board.ts'
import { applyLldEdits, cleanEdits, lldContentOf, newContent } from '../src/schema/edits.ts'
import { buildSchema } from '../src/schema/schemaModel.ts'

const load = (name: string) =>
  JSON.parse(readFileSync(new URL(`./fixtures/${name}.json`, import.meta.url), 'utf8'))

test('buildLldModel and renderLldDiagram derive valid OOP classes, interfaces, and UML relations', async () => {
  const video = load('video') as { nodes: DiagramNode[]; edges: DiagramEdge[] }
  const schema = buildSchema(video.nodes, video.edges, { context: 'Video platform' })
  const lld = buildLldModel(video.nodes, video.edges, schema, { context: 'Video platform' })

  assert.ok(lld.classes.length >= 4, 'Expected multiple LLD classes')
  assert.ok(lld.relations.length >= 1, 'Expected UML relations')
  assert.ok(lld.patterns.length >= 1, 'Expected identified design patterns')

  const classIds = new Set(lld.classes.map(c => c.id))
  for (const rel of lld.relations) {
    assert.ok(classIds.has(rel.from), `Missing source class ${rel.from}`)
    assert.ok(classIds.has(rel.to), `Missing target class ${rel.to}`)
  }

  const svg = await renderLldDiagram(lld, { title: 'Video platform', version: 1 })
  assert.ok(svg.startsWith('<svg '))
  assert.ok(svg.includes('data-node='))
})

test('buildLldBoard places LLD frame above HLD architecture in boardSvg', async () => {
  const tpl = ARCH_TEMPLATES.ecommerce
  const nodes = tpl.nodes as unknown as DiagramNode[]
  const edges = tpl.edges as unknown as DiagramEdge[]
  const schema = buildSchema(nodes, edges, { context: 'E-commerce' })
  const lld = buildLldModel(nodes, edges, schema, { context: 'E-commerce' })

  const [archSvg, lowerBoard, lldBoard] = await Promise.all([
    renderDiagram('E-commerce', nodes, edges, 1),
    buildBoard(nodes, edges, schema),
    buildLldBoard(lld, schema),
  ])

  assert.equal(lldBoard.frames.length, 1)
  assert.equal(lldBoard.frames[0].id, 'frame:lld')
  assert.ok(lldBoard.boxes.length >= 3)

  const f = lldBoard.frames[0]
  for (const b of lldBoard.boxes) {
    assert.ok(b.x >= f.x && b.x + b.width <= f.x + f.width, `Box ${b.id} exceeds frame width`)
    assert.ok(b.y >= f.y && b.y + b.height <= f.y + f.height, `Box ${b.id} exceeds frame height`)
  }

  const combined = boardSvg(archSvg, lowerBoard, {}, lldBoard)
  const lldPos = combined.indexOf('0. Low-level design (UML)')
  const archPos = combined.indexOf('HIGH-LEVEL')
  assert.ok(lldPos > 0, 'LLD section should exist in combined boardSvg')
  if (archPos > 0) {
    assert.ok(lldPos < archPos, 'LLD section should precede HLD architecture')
  }
})

test('LLD edits support modifying, deleting, adding, and sanitizing classes', () => {
  const tpl = ARCH_TEMPLATES.ecommerce
  const nodes = tpl.nodes as unknown as DiagramNode[]
  const edges = tpl.edges as unknown as DiagramEdge[]
  const schema = buildSchema(nodes, edges, { context: 'E-commerce' })
  const base = buildLldModel(nodes, edges, schema, { context: 'E-commerce' })
  const first = base.classes[0]
  assert.ok(first)

  const original = lldContentOf(first.id, base)
  assert.ok(original && original.kind === 'lld')

  const added = newContent('lld', nodes, schema)
  assert.ok(typeof added !== 'string' && added.kind === 'lld')

  const rawEdits = cleanEdits({
    [first.id]: {
      ...original,
      name: 'RenamedOrderService',
      notes: 'Updated thread-safe state transitions',
    },
    'new:custom01': {
      ...added,
      name: 'IdempotencyGuard',
      stereotype: 'strategy',
    },
    ...(base.classes[1] ? { [base.classes[1].id]: null } : {}),
  })

  const edited = applyLldEdits(base, rawEdits)
  assert.equal(edited.classes.find(c => c.id === first.id)?.name, 'RenamedOrderService')
  assert.equal(edited.classes.find(c => c.id === 'new:custom01')?.stereotype, 'strategy')
  if (base.classes[1]) {
    assert.equal(edited.classes.some(c => c.id === base.classes[1].id), false)
  }
})

test('renderHtmlReport produces self-contained HTML and escapes untrusted text', async () => {
  const tpl = ARCH_TEMPLATES.ecommerce
  const nodes = tpl.nodes as unknown as DiagramNode[]
  const edges = tpl.edges as unknown as DiagramEdge[]
  const schema = buildSchema(nodes, edges, { context: 'E-commerce' })
  const lld = buildLldModel(nodes, edges, schema, { context: 'E-commerce' })
  const [archSvg, lldSvg] = await Promise.all([
    renderDiagram('E-commerce <script>alert(1)</script>', nodes, edges, 1),
    renderLldDiagram(lld, { title: 'E-commerce', version: 1 }),
  ])

  const html = renderHtmlReport({
    title: 'E-commerce <script>alert(1)</script>',
    version: 1,
    lldSvg,
    architectureSvg: archSvg,
    lldClasses: lld.classes.map(c => ({
      name: c.name,
      stereotype: c.stereotype,
      pattern: c.pattern,
      module: c.module,
      attributes: c.attributes.map(a => `${a.visibility} ${a.name}: ${a.type}`),
      methods: c.methods.map(m => `${m.visibility} ${m.signature}: ${m.returnType}`),
      notes: '<img src=x onerror=alert(1)>',
    })),
    nodes: nodes.map(n => ({
      label: n.label || n.slug,
      slug: n.slug,
      layer: n.layer || 'application',
      description: 'Test <script>bad()</script>',
    })),
  })

  assert.ok(html.startsWith('<!doctype html>'))
  assert.ok(html.includes('Technical LLD Specification Table'))
  assert.equal(html.includes('<script>alert(1)</script>'), false)
  assert.equal(html.includes('<img src=x onerror=alert(1)>'), false)
})
