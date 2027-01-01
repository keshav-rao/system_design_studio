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
import { applyWorkflowEdits, cleanEdits, newContent, workflowContentOf } from '../src/schema/edits.ts'
import { buildSchema } from '../src/schema/schemaModel.ts'
import { buildWorkflowBoard } from '../src/workflow/workflowBoard.ts'
import { buildWorkflowModel } from '../src/workflow/workflowModel.ts'
import { renderWorkflowDiagram } from '../src/workflow/workflowSvg.ts'

const load = (name: string) =>
  JSON.parse(readFileSync(new URL(`./fixtures/${name}.json`, import.meta.url), 'utf8'))

test('buildWorkflowModel generates auth login flow matching reference structure plus domain flow', () => {
  const video = load('video') as { nodes: DiagramNode[]; edges: DiagramEdge[] }
  const schema = buildSchema(video.nodes, video.edges, { context: 'Video streaming platform' })
  const wf = buildWorkflowModel(video.nodes, video.edges, schema, { context: 'Video streaming platform' })

  assert.equal(wf.flows.length, 2, 'Expected auth flow and domain-specific flow')
  const auth = wf.flows[0]
  assert.equal(auth.id, 'auth')
  assert.equal(auth.title, 'App Login User Flow')
  assert.ok(auth.nodes.some(n => n.kind === 'decision' && /new user/i.test(n.label)))
  assert.ok(auth.nodes.some(n => n.kind === 'screen' && /signup screen/i.test(n.label)))
  assert.ok(auth.nodes.some(n => n.kind === 'screen' && /login screen/i.test(n.label)))
  assert.ok(auth.nodes.some(n => n.kind === 'terminal' && /last interaction screen/i.test(n.label)))
  assert.ok(auth.edges.some(e => e.label === 'Yes'))
  assert.ok(auth.edges.some(e => e.label === 'No'))
  assert.ok(auth.edges.some(e => e.style === 'dashed'))

  const domain = wf.flows[1]
  assert.equal(domain.id, 'video-flow')
  for (const flow of wf.flows) {
    const ids = new Set(flow.nodes.map(n => n.id))
    for (const edge of flow.edges) {
      assert.ok(ids.has(edge.from), `Missing source ${edge.from}`)
      assert.ok(ids.has(edge.to), `Missing target ${edge.to}`)
    }
  }
})

test('buildWorkflowModel derives distinct flows across ecommerce, dating, messaging, fintech, and generic apps', () => {
  const tpl = ARCH_TEMPLATES.ecommerce
  const nodes = tpl.nodes as unknown as DiagramNode[]
  const edges = tpl.edges as unknown as DiagramEdge[]

  const ecom = buildWorkflowModel(nodes, edges, undefined, { context: 'E-commerce shop' })
  assert.equal(ecom.flows[1].id, 'checkout-flow')

  const dating = buildWorkflowModel(nodes, edges, undefined, { context: 'Tinder dating app' })
  assert.equal(dating.flows[1].id, 'social-flow')

  const chat = buildWorkflowModel(nodes, edges, undefined, { context: 'WhatsApp chat' })
  assert.equal(chat.flows[1].id, 'messaging-flow')

  const bank = buildWorkflowModel(nodes, edges, undefined, { context: 'Fintech wallet bank' })
  assert.equal(bank.flows[1].id, 'fintech-flow')

  const custom = buildWorkflowModel(
    [{ id: 'svc', slug: 'habit-service', label: 'Habit Service', category: 'compute', layer: 'application' } as DiagramNode],
    [],
    undefined,
    { context: 'Habit Tracker' },
  )
  assert.equal(custom.flows[1].id, 'core-flow')
})

test('renderWorkflowDiagram renders diamonds, dark screens, dashed system boxes, and terminal pill', async () => {
  const tpl = ARCH_TEMPLATES.ecommerce
  const nodes = tpl.nodes as unknown as DiagramNode[]
  const edges = tpl.edges as unknown as DiagramEdge[]
  const wf = buildWorkflowModel(nodes, edges, undefined, { context: 'E-commerce' })

  const svg = await renderWorkflowDiagram(wf.flows[0], { title: 'E-commerce', version: 1 })
  assert.ok(svg.startsWith('<svg '))
  assert.ok(svg.includes('<polygon points='), 'Expected decision diamond polygon')
  assert.ok(svg.includes('App Login User Flow'), 'Expected flow title heading')
  assert.ok(svg.includes('data-node="wf:auth:signup-screen"'))
  assert.ok(svg.includes('data-edge='))
  assert.ok(svg.includes('stroke-dasharray="5 3"'), 'Expected dashed async edge')
})

test('buildWorkflowBoard fits every step inside its frame and precedes LLD in boardSvg', async () => {
  const tpl = ARCH_TEMPLATES.ecommerce
  const nodes = tpl.nodes as unknown as DiagramNode[]
  const edges = tpl.edges as unknown as DiagramEdge[]
  const schema = buildSchema(nodes, edges, { context: 'E-commerce' })
  const lld = buildLldModel(nodes, edges, schema, { context: 'E-commerce' })
  const wf = buildWorkflowModel(nodes, edges, schema, { context: 'E-commerce' })

  const [archSvg, lowerBoard, lldBoard, wfBoard] = await Promise.all([
    renderDiagram('E-commerce', nodes, edges, 1),
    buildBoard(nodes, edges, schema),
    buildLldBoard(lld, schema),
    buildWorkflowBoard(wf, schema),
  ])

  assert.equal(wfBoard.frames.length, 2)
  for (const frame of wfBoard.frames) {
    const inside = wfBoard.boxes.filter(b => b.frame === frame.id)
    assert.ok(inside.length >= 5)
    for (const box of inside) {
      assert.ok(box.x >= 0 && box.x + box.width <= frame.width, `Box ${box.id} exceeds frame width`)
      assert.ok(box.y >= 0 && box.y + box.height <= frame.height, `Box ${box.id} exceeds frame height`)
    }
  }

  const combined = boardSvg(archSvg, lowerBoard, {}, lldBoard, wfBoard)
  const wfPos = combined.indexOf('App workflow: App Login User Flow')
  const lldPos = combined.indexOf('0. Low-level design (UML)')
  assert.ok(wfPos > 0, 'Workflow frame should appear in combined boardSvg')
  assert.ok(wfPos < lldPos, 'Workflow should appear before LLD in combined boardSvg')
})

test('workflow edits support modifying steps, branches, adding, deleting, and sanitizing', () => {
  const tpl = ARCH_TEMPLATES.ecommerce
  const nodes = tpl.nodes as unknown as DiagramNode[]
  const edges = tpl.edges as unknown as DiagramEdge[]
  const schema = buildSchema(nodes, edges, { context: 'E-commerce' })
  const base = buildWorkflowModel(nodes, edges, schema, { context: 'E-commerce' })
  const auth = base.flows[0]
  const decision = auth.nodes.find(n => n.id === 'wf:auth:new-user')!
  const signup = auth.nodes.find(n => n.id === 'wf:auth:signup-screen')!
  const disposable = auth.nodes.find(n => n.id === 'wf:auth:su-linkedin')!

  const original = workflowContentOf(decision.id, base)
  assert.ok(original && original.kind === 'workflow')
  const added = newContent('workflow', nodes, schema)
  assert.ok(typeof added !== 'string' && added.kind === 'workflow')

  const rawEdits = cleanEdits({
    [decision.id]: {
      ...original,
      label: 'Existing Member?',
      notes: 'Switched prompt copy',
      branches: [
        ...original.branches.slice(0, 1),
        { id: 'wfe:custom', to: signup.id, label: 'VIP', style: 'dashed' },
      ],
    },
    'new:wfstep1': {
      ...added,
      flowId: 'auth',
      label: 'MFA Challenge',
      nodeKind: 'decision',
      branches: [{ id: 'wfe:mfa', to: 'wf:auth:last-screen', label: 'Verified', style: 'solid' }],
    },
    [disposable.id]: null,
  })

  const edited = applyWorkflowEdits(base, rawEdits)
  const nextAuth = edited.flows[0]
  assert.equal(nextAuth.nodes.find(n => n.id === decision.id)?.label, 'Existing Member?')
  assert.equal(nextAuth.nodes.some(n => n.id === disposable.id), false)
  assert.ok(nextAuth.edges.some(e => e.from === decision.id && e.label === 'VIP' && e.style === 'dashed'))
  assert.equal(nextAuth.nodes.find(n => n.id === 'new:wfstep1')?.kind, 'decision')
  assert.ok(nextAuth.edges.some(e => e.from === 'new:wfstep1' && e.label === 'Verified'))
})

test('renderHtmlReport includes App Logic Workflow section when provided', async () => {
  const tpl = ARCH_TEMPLATES.ecommerce
  const nodes = tpl.nodes as unknown as DiagramNode[]
  const edges = tpl.edges as unknown as DiagramEdge[]
  const schema = buildSchema(nodes, edges, { context: 'E-commerce' })
  const lld = buildLldModel(nodes, edges, schema, { context: 'E-commerce' })
  const wf = buildWorkflowModel(nodes, edges, schema, { context: 'E-commerce' })

  const [archSvg, lldSvg, workflowSvg] = await Promise.all([
    renderDiagram('E-commerce', nodes, edges, 1),
    renderLldDiagram(lld, { title: 'E-commerce', version: 1 }),
    renderWorkflowDiagram(wf.flows[0], { title: 'E-commerce', version: 1 }),
  ])

  const html = renderHtmlReport({
    title: 'E-commerce',
    version: 1,
    lldSvg,
    architectureSvg: archSvg,
    workflowSvg,
    lldClasses: [],
    nodes: [],
  })
  assert.ok(html.includes('0. App Logic Workflow'))
  assert.ok(html.includes('App Login User Flow'))
})
