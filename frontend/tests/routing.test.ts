import assert from 'node:assert/strict'
import { test } from 'node:test'
import { buildProjectRoute, parseRoute, slugifySegment } from '../src/routing.ts'

const ID = '123e4567-e89b-12d3-a456-426614174000'

test('slugifySegment creates clean url segments', () => {
  assert.equal(slugifySegment('SeatFlow Ticketing!', 'project'), 'seatflow-ticketing')
  assert.equal(slugifySegment('   ', 'fallback'), 'fallback')
})

test('buildProjectRoute produces separate questions, result, and canvas routes', () => {
  const project = { id: ID, name: 'Event Platform', app_name: 'SeatFlow' }
  assert.equal(buildProjectRoute('questions', project), `/event-platform/seatflow-${ID}-questions`)
  assert.equal(buildProjectRoute('result', project), `/event-platform/seatflow-${ID}-result`)
  assert.equal(buildProjectRoute('canvas', project), `/event-platform/seatflow-${ID}-canvas`)
})

test('parseRoute handles root, auth, and project-scoped routes', () => {
  assert.equal(parseRoute('/').page, 'home')
  assert.equal(parseRoute('/login').page, 'login')
  assert.equal(parseRoute('/signup').page, 'signup')
  assert.equal(parseRoute('/library').page, 'library')
  assert.equal(parseRoute('/projects').page, 'projects')
  assert.equal(parseRoute('/discover').page, 'discover')

  const q = parseRoute(`/event-platform/seatflow-${ID}-questions`)
  assert.equal(q.page, 'questions')
  assert.equal(q.projectId, ID)
  assert.equal(q.projectSlug, 'event-platform')
  assert.equal(q.appSlug, 'seatflow')

  const r = parseRoute(`/event-platform/seatflow-${ID}-result`)
  assert.equal(r.page, 'results')
  assert.equal(r.projectId, ID)

  const c = parseRoute(`/event-platform/seatflow-${ID}-canvas`)
  assert.equal(c.page, 'canvas')
  assert.equal(c.projectId, ID)

  // Legacy /results/:id still parses cleanly
  const legacy = parseRoute(`/results/${ID}`)
  assert.equal(legacy.page, 'results')
  assert.equal(legacy.projectId, ID)
})
