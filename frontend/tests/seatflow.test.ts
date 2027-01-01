import assert from 'node:assert/strict'
import { test } from 'node:test'
import type { DiagramEdge, DiagramNode } from '../src/diagram/model.ts'
import { buildLldModel } from '../src/lld/lldModel.ts'
import { buildFlows } from '../src/schema/flows.ts'
import { buildSchema } from '../src/schema/schemaModel.ts'
import { buildWorkflowModel } from '../src/workflow/workflowModel.ts'

const SEATFLOW_NODES: DiagramNode[] = [
  { id: 'client', slug: 'mobile-web-client', category: 'client', layer: 'client', label: 'Web & Mobile App' },
  { id: 'cdn', slug: 'cloudflare-cdn', category: 'cdn', layer: 'edge', label: 'CDN & Virtual Waiting Room' },
  { id: 'gateway', slug: 'kong-api-gateway', category: 'gateway', layer: 'gateway', label: 'API Gateway · Rate Limited' },
  { id: 'auth', slug: 'jwt-auth-service', category: 'auth', layer: 'security', label: 'Authentication & RBAC Service' },
  { id: 'event_svc', slug: 'go-microservice', category: 'compute', layer: 'application', label: 'Event Management Service' },
  { id: 'venue_svc', slug: 'go-microservice', category: 'compute', layer: 'application', label: 'Venue & Seat Inventory Service' },
  { id: 'search_svc', slug: 'go-microservice', category: 'compute', layer: 'application', label: 'Event Search Service' },
  { id: 'booking_svc', slug: 'go-microservice', category: 'compute', layer: 'application', label: 'Booking & Seat Hold Service' },
  { id: 'payment_svc', slug: 'go-microservice', category: 'compute', layer: 'application', label: 'Payment & Refund Service' },
  { id: 'ticket_svc', slug: 'go-microservice', category: 'compute', layer: 'application', label: 'Ticket & QR Verification Service' },
  { id: 'notification', slug: 'go-microservice', category: 'compute', layer: 'application', label: 'Notification Service' },
  { id: 'broker', slug: 'apache-kafka', category: 'streaming', layer: 'async', label: 'Kafka · Domain Event Stream' },
  { id: 'main_db', slug: 'postgresql', category: 'database', layer: 'data', label: 'PostgreSQL · Authoritative Store' },
  { id: 'redis', slug: 'redis-cache', category: 'cache', layer: 'data', label: 'Redis · Hot Cache & Hold TTLs' },
  { id: 'search_index', slug: 'elasticsearch', category: 'search', layer: 'data', label: 'Search Index · Events' },
  { id: 'olap', slug: 'clickhouse-olap', category: 'analytics', layer: 'data', label: 'Analytics Warehouse · Sales' },
  { id: 'object_storage', slug: 'aws-s3', category: 'storage', layer: 'storage', label: 'Object Storage · Event & Ticket Assets' },
  { id: 'push', slug: 'firebase-fcm', category: 'notification', layer: 'infra', label: 'Email / SMS / Push Providers' },
]

const SEATFLOW_EDGES: DiagramEdge[] = [
  { source_id: 'client', target_id: 'gateway', protocol: 'HTTPS', label: 'Booking & search API' },
  { source_id: 'gateway', target_id: 'auth', protocol: 'HTTPS', label: 'Verify JWT & RBAC' },
  { source_id: 'gateway', target_id: 'event_svc', protocol: 'HTTPS', label: 'Manage events' },
  { source_id: 'event_svc', target_id: 'main_db', protocol: 'SQL', label: 'Persist events' },
  { source_id: 'gateway', target_id: 'venue_svc', protocol: 'HTTPS', label: 'Seating maps' },
  { source_id: 'venue_svc', target_id: 'main_db', protocol: 'SQL', label: 'Persist venues & seats' },
  { source_id: 'gateway', target_id: 'search_svc', protocol: 'HTTPS', label: 'Search events' },
  { source_id: 'gateway', target_id: 'booking_svc', protocol: 'HTTPS', label: 'Hold & book seats' },
  { source_id: 'booking_svc', target_id: 'redis', protocol: 'RESP', label: 'Hold TTL hint' },
  { source_id: 'booking_svc', target_id: 'main_db', protocol: 'SQL', label: 'Atomic seat hold & booking' },
  { source_id: 'booking_svc', target_id: 'payment_svc', protocol: 'HTTPS', label: 'Initiate payment' },
  { source_id: 'payment_svc', target_id: 'main_db', protocol: 'SQL', label: 'Persist payment & outbox' },
  { source_id: 'payment_svc', target_id: 'broker', protocol: 'Kafka', label: 'PaymentCaptured' },
  { source_id: 'broker', target_id: 'ticket_svc', protocol: 'Kafka', label: 'BookingConfirmed' },
  { source_id: 'gateway', target_id: 'ticket_svc', protocol: 'HTTPS', label: 'Verify QR ticket' },
  { source_id: 'ticket_svc', target_id: 'main_db', protocol: 'SQL', label: 'Atomic ticket scan' },
  { source_id: 'ticket_svc', target_id: 'broker', protocol: 'Kafka', label: 'TicketScanned' },
  { source_id: 'broker', target_id: 'notification', protocol: 'Kafka', label: 'Send alerts' },
  { source_id: 'notification', target_id: 'push', protocol: 'HTTPS', label: 'Email/SMS/Push' },
  { source_id: 'search_svc', target_id: 'search_index', protocol: 'HTTPS', label: 'Query events index' },
  { source_id: 'event_svc', target_id: 'object_storage', protocol: 'S3 API', label: 'Store event posters' },
  { source_id: 'broker', target_id: 'olap', protocol: 'Kafka', label: 'Sales & attendance' },
]

const FORBIDDEN = /\b(transcod\w*|hls|m3u8|mpeg[- ]?dash|drm|playback session|watch history|upload_sessions|channel_subscriptions)\b/i

test('SeatFlow schema, LLD, operation flows, and workflows stay 100% in event_ticketing domain', () => {
  const ctx = 'SeatFlow — Real-Time Event Booking & Ticketing Platform with Organizer dashboard'
  const schema = buildSchema(SEATFLOW_NODES, SEATFLOW_EDGES, { context: ctx })
  const lld = buildLldModel(SEATFLOW_NODES, SEATFLOW_EDGES, schema, { context: ctx })
  const opFlows = buildFlows(SEATFLOW_NODES, SEATFLOW_EDGES, schema)
  const wf = buildWorkflowModel(SEATFLOW_NODES, SEATFLOW_EDGES, schema, { context: ctx })

  // No video leakage in ANY artifact
  assert.equal(FORBIDDEN.test(JSON.stringify(schema)), false, 'Video term leaked into schema')
  assert.equal(FORBIDDEN.test(JSON.stringify(lld)), false, 'Video term leaked into LLD')
  assert.equal(FORBIDDEN.test(JSON.stringify(opFlows)), false, 'Video term leaked into operation flows')
  assert.equal(FORBIDDEN.test(JSON.stringify(wf)), false, 'Video term leaked into app workflow')

  // Required SeatFlow tables
  const tableNames = new Set(schema.tables.map(t => t.name))
  for (const required of ['events', 'venues', 'seats', 'seat_holds', 'bookings', 'booking_items', 'payments', 'tickets', 'refunds']) {
    assert.ok(tableNames.has(required), `Missing required table ${required}`)
  }

  // Search index and bucket must match ticketing, not video
  const searchStore = schema.stores.find(s => s.kind === 'index')
  assert.equal(searchStore?.title, 'events')
  const fileStore = schema.stores.find(s => s.kind === 'files')
  assert.ok(fileStore?.rows.some(([k]) => k.includes('events/')))
  assert.ok(!fileStore?.rows.some(([k]) => k.includes('vod/')))

  // LLD contains concurrency/idempotency ticketing patterns
  const classNames = new Set(lld.classes.map(c => c.name))
  assert.ok(classNames.has('SeatHoldLockStrategy'))
  assert.ok(classNames.has('BookingIdempotencyGuard'))
  assert.ok(!classNames.has('MediaPipelineFactory'))

  // Operation flows include seat booking and QR verification
  const opIds = new Set(opFlows.map(f => f.id))
  assert.ok(opIds.has('ticket-booking'))
  assert.ok(opIds.has('ticket-verify'))

  // App workflow includes Seat Hold, Booking & QR Verification flow
  assert.equal(wf.flows[1]?.id, 'ticketing-flow')
})
