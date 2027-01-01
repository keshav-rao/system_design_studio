import assert from 'node:assert/strict'
import { test } from 'node:test'
import type { DiagramEdge, DiagramNode } from '../src/diagram/model.ts'
import { buildLldModel } from '../src/lld/lldModel.ts'
import { buildSchema } from '../src/schema/schemaModel.ts'
import { buildWorkflowModel } from '../src/workflow/workflowModel.ts'

const FOODFLEET_NODES: DiagramNode[] = [
  { id: 'client', slug: 'mobile-web-client', category: 'client', layer: 'client', label: 'Customer / Restaurant / Delivery Apps' },
  { id: 'gateway', slug: 'kong-api-gateway', category: 'gateway', layer: 'gateway', label: 'API Gateway · Rate Limited' },
  { id: 'auth', slug: 'jwt-auth-service', category: 'auth', layer: 'security', label: 'Authentication & RBAC Service' },
  { id: 'user_svc', slug: 'go-microservice', category: 'compute', layer: 'application', label: 'User Service' },
  { id: 'restaurant_svc', slug: 'go-microservice', category: 'compute', layer: 'application', label: 'Restaurant Service' },
  { id: 'menu_svc', slug: 'go-microservice', category: 'compute', layer: 'application', label: 'Menu Service' },
  { id: 'search_svc', slug: 'go-microservice', category: 'compute', layer: 'application', label: 'Search & Discovery Service' },
  { id: 'cart_svc', slug: 'go-microservice', category: 'compute', layer: 'application', label: 'Cart Service' },
  { id: 'order_svc', slug: 'go-microservice', category: 'compute', layer: 'application', label: 'Order Service' },
  { id: 'payment_svc', slug: 'go-microservice', category: 'compute', layer: 'application', label: 'Payment & Refund Service' },
  { id: 'dispatch_svc', slug: 'go-microservice', category: 'compute', layer: 'application', label: 'Delivery Assignment Service' },
  { id: 'tracking_svc', slug: 'go-microservice', category: 'compute', layer: 'application', label: 'Location Tracking Service' },
  { id: 'review_svc', slug: 'go-microservice', category: 'compute', layer: 'application', label: 'Review & Rating Service' },
  { id: 'admin_svc', slug: 'go-microservice', category: 'compute', layer: 'application', label: 'Admin & Disputes Service' },
  { id: 'broker', slug: 'apache-kafka', category: 'streaming', layer: 'async', label: 'Kafka · Order & Delivery Events' },
  { id: 'main_db', slug: 'postgresql', category: 'database', layer: 'data', label: 'PostgreSQL · Authoritative Store' },
  { id: 'redis', slug: 'redis-cache', category: 'cache', layer: 'data', label: 'Redis · Cache, Cart & Geo State' },
  { id: 'search_index', slug: 'elasticsearch', category: 'search', layer: 'data', label: 'Geo & Menu Search Index' },
]

const FOODFLEET_EDGES: DiagramEdge[] = [
  { source_id: 'client', target_id: 'gateway', protocol: 'HTTPS' },
  { source_id: 'gateway', target_id: 'auth', protocol: 'HTTPS' },
  { source_id: 'auth', target_id: 'main_db', protocol: 'SQL' },
  { source_id: 'gateway', target_id: 'user_svc', protocol: 'HTTPS' },
  { source_id: 'user_svc', target_id: 'main_db', protocol: 'SQL' },
  { source_id: 'gateway', target_id: 'restaurant_svc', protocol: 'HTTPS' },
  { source_id: 'restaurant_svc', target_id: 'main_db', protocol: 'SQL' },
  { source_id: 'gateway', target_id: 'menu_svc', protocol: 'HTTPS' },
  { source_id: 'menu_svc', target_id: 'main_db', protocol: 'SQL' },
  { source_id: 'gateway', target_id: 'search_svc', protocol: 'HTTPS' },
  { source_id: 'search_svc', target_id: 'search_index', protocol: 'HTTPS' },
  { source_id: 'gateway', target_id: 'cart_svc', protocol: 'HTTPS' },
  { source_id: 'cart_svc', target_id: 'main_db', protocol: 'SQL' },
  { source_id: 'cart_svc', target_id: 'redis', protocol: 'RESP' },
  { source_id: 'gateway', target_id: 'order_svc', protocol: 'HTTPS' },
  { source_id: 'order_svc', target_id: 'main_db', protocol: 'SQL' },
  { source_id: 'order_svc', target_id: 'payment_svc', protocol: 'HTTPS' },
  { source_id: 'payment_svc', target_id: 'main_db', protocol: 'SQL' },
  { source_id: 'gateway', target_id: 'dispatch_svc', protocol: 'HTTPS' },
  { source_id: 'dispatch_svc', target_id: 'main_db', protocol: 'SQL' },
  { source_id: 'dispatch_svc', target_id: 'redis', protocol: 'RESP' },
  { source_id: 'gateway', target_id: 'tracking_svc', protocol: 'HTTPS' },
  { source_id: 'tracking_svc', target_id: 'redis', protocol: 'RESP' },
  { source_id: 'gateway', target_id: 'review_svc', protocol: 'HTTPS' },
  { source_id: 'review_svc', target_id: 'main_db', protocol: 'SQL' },
  { source_id: 'gateway', target_id: 'admin_svc', protocol: 'HTTPS' },
  { source_id: 'admin_svc', target_id: 'main_db', protocol: 'SQL' },
]

test('FoodFleet has zero ticketing/dating leakage, proper pluralization, clean ownership, and 3-actor workflow', () => {
  const ctx = 'FoodFleet — Food Delivery Marketplace'
  const schema = buildSchema(FOODFLEET_NODES, FOODFLEET_EDGES, { context: ctx })
  const lld = buildLldModel(FOODFLEET_NODES, FOODFLEET_EDGES, schema, { context: ctx })
  const wf = buildWorkflowModel(FOODFLEET_NODES, FOODFLEET_EDGES, schema, { context: ctx })

  const lldBlob = JSON.stringify(lld)
  assert.ok(!/SeatHoldLockStrategy|BookingIdempotencyGuard|bookingId|seatId|eventId/i.test(lldBlob), 'Ticketing concepts leaked into FoodFleet LLD')
  assert.ok(!/Deliverie\b/.test(lldBlob), 'Deliverie pluralization typo present')
  assert.ok(!/getCandidates/i.test(lldBlob), 'Dating getCandidates leaked into SearchDiscoveryService')

  // Payment must NOT carry booking_id in food delivery
  const paymentTable = schema.tables.find(t => t.name === 'payments')
  assert.ok(paymentTable)
  assert.ok(!paymentTable.columns.some(c => c.name === 'booking_id'), 'booking_id should be stripped from Payment when bookings table is absent')

  // Food-delivery-native strategies exist and attach to the right owners
  const names = new Set(lld.classes.map(c => c.name))
  assert.ok(names.has('DeliveryClaimLockStrategy'))
  assert.ok(names.has('OrderIdempotencyGuard'))
  assert.ok(names.has('Delivery'))
  assert.ok(names.has('DeliveryStatus'))

  // Check clean service ownership & no generic execute() stubs on User, Menu, Admin
  const userSvc = lld.classes.find(c => c.name === 'UserService')
  const menuSvc = lld.classes.find(c => c.name === 'MenuService')
  const adminSvc = lld.classes.find(c => c.name === 'AdminDisputesService')
  const cartSvc = lld.classes.find(c => c.name === 'CartService')
  for (const [label, svc] of [['UserService', userSvc], ['MenuService', menuSvc], ['AdminDisputesService', adminSvc]] as const) {
    assert.ok(svc, `Missing ${label}`)
    assert.ok(!svc.methods.some(m => m.signature.startsWith('execute(')), `${label} fell back to generic execute() stub`)
  }
  assert.ok(cartSvc && !cartSvc.methods.some(m => /order/i.test(m.signature)), 'CartService should not own order methods')

  // Dispute owned by AdminDisputesService, not ReviewRatingService
  const dispute = lld.classes.find(c => c.name === 'Dispute')
  assert.equal(dispute?.ownerNodeId, 'admin_svc')

  // Auth workflow differentiates the two "No" branches
  const auth = wf.flows[0]
  const noBranches = auth.edges.filter(e => e.from === 'wf:auth:creds-ok' && /^No/.test(e.label ?? '')).map(e => e.label)
  assert.equal(new Set(noBranches).size, 2, 'Expected two distinct No branch labels on Correct Email Credentials?')

  // FoodFleet actor diamond draws all 3 actors (Customer, Restaurant, Delivery Partner)
  const foodFlow = wf.flows[1]
  assert.equal(foodFlow?.id, 'food-delivery-flow')
  const actorLabels = new Set(foodFlow.edges.filter(e => e.from === 'wf:food-delivery-flow:role').map(e => e.label))
  assert.ok(actorLabels.has('Customer'))
  assert.ok(actorLabels.has('Restaurant'))
  assert.ok(actorLabels.has('Delivery Partner'))
})
