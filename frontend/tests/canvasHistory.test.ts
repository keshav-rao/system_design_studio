import assert from 'node:assert/strict'
import { test } from 'node:test'
import {
  createCanvasHistory,
  MAX_HISTORY,
  pushCanvasHistory,
  stepRedo,
  stepUndo,
  type CanvasSnapshot,
} from '../src/project/canvasHistory.ts'

const snap = (label: string, x = 10, hidden = false): CanvasSnapshot => ({
  name: `Project ${label}`,
  nodes: [
    {
      id: 'n1',
      type: 'sketch',
      position: { x, y: 20 },
      selected: true,
      data: { label, slug: 'postgresql', category: 'database', color: '#34d399' },
    },
  ],
  edges: [{ id: 'e1', source: 'n1', target: 'n1', selected: true }],
  view: hidden ? { hidden: true } : {},
})

test('undo and redo restore full canvas state across nodes, edges, name, and view', () => {
  let h = createCanvasHistory()
  const s0 = snap('v0', 10, false)
  const s1 = snap('v1', 120, false)
  const s2 = snap('v2', 120, true)

  h = pushCanvasHistory(h, s0, '', 1000)
  h = pushCanvasHistory(h, s1, '', 2000)
  assert.equal(h.past.length, 2)
  assert.equal(h.future.length, 0)

  // Undo s2 -> s1
  const u1 = stepUndo(h, s2)
  assert.ok(u1.snapshot)
  assert.equal(u1.snapshot.name, 'Project v1')
  assert.equal(u1.snapshot.nodes[0].position.x, 120)
  assert.equal(u1.snapshot.view.hidden, undefined)
  assert.equal('selected' in u1.snapshot.nodes[0], false)
  assert.equal('selected' in u1.snapshot.edges[0], false)
  h = u1.history

  // Undo s1 -> s0
  const u2 = stepUndo(h, u1.snapshot)
  assert.ok(u2.snapshot)
  assert.equal(u2.snapshot.name, 'Project v0')
  assert.equal(u2.snapshot.nodes[0].position.x, 10)
  h = u2.history

  // Extra undo on empty past is a no-op
  const emptyUndo = stepUndo(h, u2.snapshot)
  assert.equal(emptyUndo.snapshot, null)

  // Redo s0 -> s1 -> s2
  const r1 = stepRedo(h, u2.snapshot)
  assert.ok(r1.snapshot)
  assert.equal(r1.snapshot.name, 'Project v1')
  h = r1.history

  const r2 = stepRedo(h, r1.snapshot)
  assert.ok(r2.snapshot)
  assert.equal(r2.snapshot.name, 'Project v2')
  assert.equal(r2.snapshot.view.hidden, true)
  h = r2.history

  // Extra redo on empty future is a no-op
  const emptyRedo = stepRedo(h, r2.snapshot)
  assert.equal(emptyRedo.snapshot, null)
})

test('a new edit after undo clears the redo stack', () => {
  let h = createCanvasHistory()
  h = pushCanvasHistory(h, snap('v0'), '', 1000)
  h = pushCanvasHistory(h, snap('v1'), '', 2000)
  const u1 = stepUndo(h, snap('v2'))
  assert.equal(u1.history.future.length, 1)

  const branched = pushCanvasHistory(u1.history, u1.snapshot!, '', 3000)
  assert.equal(branched.future.length, 0)
  assert.equal(branched.past.length, 2)
})

test('rapid typing in the same groupKey coalesces into one undo step', () => {
  let h = createCanvasHistory()
  h = pushCanvasHistory(h, snap('A'), 'inspector:label:n1', 1000)
  h = pushCanvasHistory(h, snap('AB'), 'inspector:label:n1', 1200)
  h = pushCanvasHistory(h, snap('ABC'), 'inspector:label:n1', 1400)
  assert.equal(h.past.length, 1)
  assert.equal(h.past[0].nodes[0].data.label, 'A')

  // After coalesce window or with a different key, pushes a new step
  h = pushCanvasHistory(h, snap('ABCD'), 'inspector:label:n1', 4000)
  assert.equal(h.past.length, 2)
  h = pushCanvasHistory(h, snap('ABCD!'), 'diagram:name', 4100)
  assert.equal(h.past.length, 3)
})

test('history is bounded to MAX_HISTORY entries', () => {
  let h = createCanvasHistory()
  for (let i = 0; i < MAX_HISTORY + 15; i++) {
    h = pushCanvasHistory(h, snap(`v${i}`), '', i * 2000)
  }
  assert.equal(h.past.length, MAX_HISTORY)
  assert.equal(h.past[0].nodes[0].data.label, 'v15')
})
