import assert from 'node:assert/strict'
import { test } from 'node:test'
import { blankDiagram, fingerprint, fromDocument, hasUnsavedChanges, toDocument, type Diagram } from '../src/project/canvasDocument.ts'

const make = (): Diagram => ({
  ...blankDiagram(), name: 'Shop',
  nodes: [{ id: 'a', type: 'sketch', position: { x: 1, y: 2 }, data: { label: 'API', slug: 'go', category: 'compute', color: '#fff' } }],
  edges: [{ id: 'e', source: 'a', target: 'a', label: 'Calls' }],
})

test('only real edits count as unsaved changes', () => {
  const d = make()
  d.baseline = fingerprint(d)
  assert.equal(hasUnsavedChanges(d), false)
  const harmless: Diagram = { ...d, updated: 'later', nodes: [{ ...d.nodes[0], selected: true, measured: { width: 9, height: 9 } }], edges: [{ ...d.edges[0], selected: true }] }
  assert.equal(hasUnsavedChanges(harmless), false)
  const edits: Partial<Diagram>[] = [
    { name: 'Other' }, { nodes: [] }, { edges: [] },
    { nodes: [{ ...d.nodes[0], position: { x: 50, y: 2 } }] },
    { nodes: [{ ...d.nodes[0], data: { ...d.nodes[0].data, label: 'X' } }] },
    { nodes: [{ ...d.nodes[0], data: { ...d.nodes[0].data, description: 'note' } }] },
    { edges: [{ ...d.edges[0], label: 'Sends' }] },
  ]
  for (const e of edits) assert.equal(hasUnsavedChanges({ ...d, ...e }), true, JSON.stringify(e))
})

test('a blank canvas needs no saving; older browser drafts do', () => {
  assert.equal(hasUnsavedChanges(blankDiagram()), false)
  assert.equal(hasUnsavedChanges(make()), true)
})

test('documents round-trip without editor state', () => {
  const d = make()
  const doc = toDocument({ nodes: [{ ...d.nodes[0], selected: true, dragging: true }], edges: [{ ...d.edges[0], selected: true }] })
  assert.doesNotMatch(JSON.stringify(doc), /selected|dragging/)
  assert.equal(fingerprint({ name: d.name, ...fromDocument(JSON.parse(JSON.stringify(doc))) }), fingerprint(d))
})

test('broken documents are refused', () => {
  for (const bad of [null, {}, { nodes: {}, edges: [] }, { nodes: [null], edges: [] }, { nodes: [{ id: 'a' }], edges: [] }, { nodes: [], edges: [{ id: 'e' }] }, { nodes: [{ id: 'a', position: { x: '1', y: 2 }, data: { label: 'x', slug: 'y' } }], edges: [] }])
    assert.throws(() => fromDocument(bad))
})
