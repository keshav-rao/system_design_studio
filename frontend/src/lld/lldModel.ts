// Derives an object-oriented Low-Level Design (LLD) — classes, interfaces,
// enums, repositories, design patterns, and UML relationships — from the
// HLD components, connections, and derived schema.
import { nodeName, shapeOf, type DiagramEdge, type DiagramNode } from '../diagram/model.ts'
import type { DomainEntity, SchemaModel } from '../schema/schemaModel.ts'

export type LldStereotype =
  | 'interface'
  | 'service'
  | 'repository'
  | 'entity'
  | 'strategy'
  | 'enum'
  | 'controller'

export type LldRelationKind = 'implements' | 'extends' | 'composition' | 'association'

export interface LldAttribute {
  visibility: '+' | '-' | '#'
  name: string
  type: string
}

export interface LldMethod {
  visibility: '+' | '-' | '#'
  signature: string
  returnType: string
}

export interface LldClass {
  id: string
  name: string
  stereotype: LldStereotype
  pattern: string
  module: string
  ownerNodeId?: string
  attributes: LldAttribute[]
  methods: LldMethod[]
  notes: string
  proposed?: boolean
}

export interface LldRelation {
  id: string
  from: string
  to: string
  kind: LldRelationKind
  label: string
}

export interface LldPatternSummary {
  name: string
  where: string
  why: string
}

export interface LldModel {
  classes: LldClass[]
  relations: LldRelation[]
  patterns: LldPatternSummary[]
  solidNotes: string[]
}

const pascal = (s: string) =>
  s
    .replace(/[^a-zA-Z0-9]+/g, ' ')
    .trim()
    .split(/\s+/)
    .filter(Boolean)
    .map(w => w[0].toUpperCase() + w.slice(1))
    .join('') || 'Component'

const camel = (s: string) => {
  const p = pascal(s)
  return p ? p[0].toLowerCase() + p.slice(1) : 'item'
}

const tsType = (native: string, type: string): string => {
  if (type === 'id' || /uuid/i.test(native)) return 'UUID'
  if (type === 'int' || type === 'big' || /int/i.test(native)) return 'number'
  if (type === 'float' || type === 'money' || /numeric|decimal/i.test(native)) return 'number'
  if (type === 'bool' || /bool/i.test(native)) return 'boolean'
  if (type === 'ts' || type === 'date' || /time|date/i.test(native)) return 'Instant'
  if (type === 'json' || /json|object/i.test(native)) return 'Record<string, unknown>'
  return 'string'
}

export const lldBoxId = (name: string) => `lld:${name}`

export function buildLldModel(
  nodes: DiagramNode[],
  edges: DiagramEdge[],
  schema: SchemaModel,
  { context = '', entities = [] }: { context?: string; entities?: DomainEntity[] } = {},
): LldModel {
  if (!nodes.length) {
    return { classes: [], relations: [], patterns: [], solidNotes: [] }
  }

  const byId = new Map(nodes.map(n => [n.id, n]))
  const kindOf = new Map(nodes.map(n => [n.id, shapeOf(n)]))
  const links = edges.filter(
    e => byId.has(e.source_id) && byId.has(e.target_id) && e.source_id !== e.target_id,
  )
  const fullText = `${context} ${nodes.map(n => `${n.slug} ${n.label ?? ''}`).join(' ')}`.toLowerCase()

  const classes: LldClass[] = []
  const relations: LldRelation[] = []
  const patterns: LldPatternSummary[] = []
  const seenNames = new Set<string>()
  const seenRel = new Set<string>()

  const addClass = (cls: Omit<LldClass, 'id'> & { id?: string }): LldClass => {
    let finalName = cls.name
    for (let i = 2; seenNames.has(finalName); i++) finalName = `${cls.name}${i}`
    seenNames.add(finalName)
    const item: LldClass = { ...cls, id: cls.id ?? lldBoxId(finalName), name: finalName }
    classes.push(item)
    return item
  }

  const addRel = (from: string, to: string, kind: LldRelationKind, label: string) => {
    if (from === to) return
    const key = `${from}|${to}|${kind}`
    if (seenRel.has(key)) return
    seenRel.add(key)
    relations.push({ id: `rel:${from}->${to}:${kind}`, from, to, kind, label })
  }

  const addPattern = (name: string, where: string, why: string) => {
    if (!patterns.some(p => p.name === name && p.where === where)) {
      patterns.push({ name, where, why })
    }
  }

  // 1. Gateway / Controller & Rate Limiter Strategy
  const gateways = nodes.filter(
    n => kindOf.get(n.id) === 'gateway' && !/websocket/i.test(`${n.slug} ${n.label ?? ''}`),
  )
  let rateLimiterIfc: LldClass | null = null
  let gatewayCtrl: LldClass | null = null
  if (gateways.length) {
    const gw = gateways[0]
    rateLimiterIfc = addClass({
      name: 'RateLimiterStrategy',
      stereotype: 'interface',
      pattern: 'Strategy',
      module: 'Interfaces & Strategies',
      ownerNodeId: gw.id,
      attributes: [],
      methods: [
        { visibility: '+', signature: 'allowRequest(clientKey: string, cost: number)', returnType: 'boolean' },
        { visibility: '+', signature: 'remainingQuota(clientKey: string)', returnType: 'number' },
      ],
      notes: 'Open/Closed Principle: swap TokenBucket or SlidingWindow without changing gateway routing.',
    })
    const limiterImpl = addClass({
      name: 'TokenBucketRateLimiter',
      stereotype: 'strategy',
      pattern: 'Strategy',
      module: 'Interfaces & Strategies',
      ownerNodeId: gw.id,
      attributes: [
        { visibility: '-', name: 'capacity', type: 'number' },
        { visibility: '-', name: 'refillRatePerSec', type: 'number' },
        { visibility: '-', name: 'store', type: 'CacheStrategy' },
      ],
      methods: [
        { visibility: '+', signature: 'allowRequest(clientKey: string, cost: number)', returnType: 'boolean' },
        { visibility: '+', signature: 'remainingQuota(clientKey: string)', returnType: 'number' },
      ],
      notes: 'Atomic Lua/Redis token refill prevents race conditions under concurrent bursts.',
    })
    addRel(limiterImpl.id, rateLimiterIfc.id, 'implements', 'implements')

    gatewayCtrl = addClass({
      name: 'ApiGatewayRouter',
      stereotype: 'controller',
      pattern: 'Front Controller',
      module: 'Core Services',
      ownerNodeId: gw.id,
      attributes: [
        { visibility: '-', name: 'rateLimiter', type: 'RateLimiterStrategy' },
        { visibility: '-', name: 'routes', type: 'Map<string, ServiceHandler>' },
      ],
      methods: [
        { visibility: '+', signature: 'dispatch(req: HttpRequest)', returnType: 'HttpResponse' },
        { visibility: '-', signature: 'authenticate(headers: Headers)', returnType: 'Principal' },
      ],
      notes: 'Single ingress enforcement for TLS, auth verification, and bounded request timeouts.',
    })
    addRel(gatewayCtrl.id, rateLimiterIfc.id, 'association', 'enforces')
    addPattern(
      'Strategy (Rate Limiting)',
      `${gatewayCtrl.name} → ${rateLimiterIfc.name}`,
      'Decouples throttling algorithm (Token Bucket / Sliding Window) from HTTP routing.',
    )
  }

  // 2. Cache Strategy & Adapter
  const caches = nodes.filter(n => kindOf.get(n.id) === 'cache')
  let cacheIfc: LldClass | null = null
  if (caches.length) {
    const cacheNode = caches[0]
    cacheIfc = addClass({
      name: 'CacheStrategy',
      stereotype: 'interface',
      pattern: 'Strategy / Cache-Aside',
      module: 'Interfaces & Strategies',
      ownerNodeId: cacheNode.id,
      attributes: [],
      methods: [
        { visibility: '+', signature: 'get<T>(key: string)', returnType: 'Promise<T | null>' },
        { visibility: '+', signature: 'set<T>(key: string, val: T, ttlSec: number)', returnType: 'Promise<void>' },
        { visibility: '+', signature: 'invalidate(key: string)', returnType: 'Promise<void>' },
      ],
      notes: 'Dependency Inversion: services depend on CacheStrategy rather than a concrete Redis client.',
    })
    const cacheImpl = addClass({
      name: `${pascal(nodeName(cacheNode).split('·')[0])}Adapter`,
      stereotype: 'repository',
      pattern: 'Adapter / Cache-Aside',
      module: 'Repositories & Stores',
      ownerNodeId: cacheNode.id,
      attributes: [
        { visibility: '-', name: 'clientPool', type: 'ConnectionPool' },
        { visibility: '-', name: 'defaultTtlSec', type: 'number' },
      ],
      methods: [
        { visibility: '+', signature: 'get<T>(key: string)', returnType: 'Promise<T | null>' },
        { visibility: '+', signature: 'set<T>(key: string, val: T, ttlSec: number)', returnType: 'Promise<void>' },
        { visibility: '+', signature: 'invalidate(key: string)', returnType: 'Promise<void>' },
      ],
      notes: 'Applies TTL jitter and single-flight coalescing to prevent cache stampedes.',
    })
    addRel(cacheImpl.id, cacheIfc.id, 'implements', 'implements')
    addPattern(
      'Cache-Aside + Adapter',
      `${cacheImpl.name} → ${cacheIfc.name}`,
      'Keeps hot reads in memory with bounded TTLs while database remains authoritative.',
    )
  }

  // 3. Object Storage Provider
  const buckets = nodes.filter(n => kindOf.get(n.id) === 'bucket')
  let storageIfc: LldClass | null = null
  if (buckets.length) {
    const b = buckets[0]
    storageIfc = addClass({
      name: 'ObjectStorageProvider',
      stereotype: 'interface',
      pattern: 'Adapter / Factory',
      module: 'Interfaces & Strategies',
      ownerNodeId: b.id,
      attributes: [],
      methods: [
        { visibility: '+', signature: 'createPresignedPutUrl(key: string, ttlSec: number)', returnType: 'SignedUrl' },
        { visibility: '+', signature: 'getObjectStream(key: string)', returnType: 'ReadableStream' },
      ],
      notes: 'Direct signed URL uploads prevent large binary payloads from saturating app servers.',
    })
    const storageImpl = addClass({
      name: 'S3ObjectStorageAdapter',
      stereotype: 'repository',
      pattern: 'Adapter',
      module: 'Repositories & Stores',
      ownerNodeId: b.id,
      attributes: [
        { visibility: '-', name: 'bucketName', type: 'string' },
        { visibility: '-', name: 'kmsKeyId', type: 'string' },
      ],
      methods: [
        { visibility: '+', signature: 'createPresignedPutUrl(key: string, ttlSec: number)', returnType: 'SignedUrl' },
        { visibility: '+', signature: 'getObjectStream(key: string)', returnType: 'ReadableStream' },
      ],
      notes: 'Enforces server-side encryption (KMS) and short-lived scoped presigned URLs.',
    })
    addRel(storageImpl.id, storageIfc.id, 'implements', 'implements')
  }

  // 4. Event Publisher / Observer
  const queues = nodes.filter(
    n => kindOf.get(n.id) === 'queue' && !/dead.?letter|\bdlq\b/i.test(`${n.slug} ${n.label ?? ''}`),
  )
  let eventPubIfc: LldClass | null = null
  if (queues.length || schema.events.length) {
    const q = queues[0]
    eventPubIfc = addClass({
      name: 'DomainEventPublisher',
      stereotype: 'interface',
      pattern: 'Observer / Outbox',
      module: 'Interfaces & Strategies',
      ownerNodeId: q?.id,
      attributes: [],
      methods: [
        { visibility: '+', signature: 'publish(event: DomainEvent)', returnType: 'Promise<void>' },
        { visibility: '+', signature: 'publishBatch(events: DomainEvent[])', returnType: 'Promise<void>' },
      ],
      notes: 'Decouples domain write transactions from downstream async consumers.',
    })
    const outboxRelay = addClass({
      name: 'OutboxEventRelay',
      stereotype: 'service',
      pattern: 'Transactional Outbox',
      module: 'Core Services',
      ownerNodeId: q?.id,
      attributes: [
        { visibility: '-', name: 'maxRetries', type: 'number' },
        { visibility: '-', name: 'dlqTopic', type: 'string' },
      ],
      methods: [
        { visibility: '+', signature: 'publish(event: DomainEvent)', returnType: 'Promise<void>' },
        { visibility: '+', signature: 'relayPendingBatch()', returnType: 'Promise<number>' },
        { visibility: '-', signature: 'moveToDeadLetter(event: DomainEvent)', returnType: 'Promise<void>' },
      ],
      notes: 'Idempotent publisher with exponential backoff and bounded DLQ quarantine.',
    })
    addRel(outboxRelay.id, eventPubIfc.id, 'implements', 'implements')
    addPattern(
      'Observer + Transactional Outbox',
      `${outboxRelay.name} → ${eventPubIfc.name}`,
      'Guarantees at-least-once event delivery without dual-write inconsistencies.',
    )
  }

  // 5. Repositories per Database
  const dbNodes = nodes.filter(n => kindOf.get(n.id) === 'database')
  const repoByNodeId = new Map<string, LldClass>()
  for (const db of dbNodes) {
    const ownedTables = schema.tables.filter(t => t.store === db.id)
    const primaryTable = ownedTables[0]
    const entityLabel = primaryTable ? pascal(primaryTable.name.replace(/s$/, '')) : 'Record'
    const repoIfc = addClass({
      name: `${pascal(nodeName(db).split('·')[0])}Repository`,
      stereotype: 'repository',
      pattern: 'Repository',
      module: 'Repositories & Stores',
      ownerNodeId: db.id,
      attributes: [
        { visibility: '-', name: 'pool', type: 'DbConnectionPool' },
        { visibility: '-', name: 'readReplicaPool', type: 'DbConnectionPool' },
      ],
      methods: [
        { visibility: '+', signature: `findById(id: UUID)`, returnType: `Promise<${entityLabel} | null>` },
        { visibility: '+', signature: `save(entity: ${entityLabel})`, returnType: `Promise<${entityLabel}>` },
        { visibility: '+', signature: 'withTransaction<T>(fn: TxCallback<T>)', returnType: 'Promise<T>' },
      ],
      notes: 'Encapsulates parameterized queries, optimistic locking (version), and connection pooling.',
    })
    repoByNodeId.set(db.id, repoIfc)
  }

  // 6. Services / Workers (capped cleanly at top 8 services so canvas stays readable)
  const serviceNodes = nodes
    .filter(n => ['vm', 'worker'].includes(kindOf.get(n.id)!))
    .slice(0, 8)
  const serviceClassByNodeId = new Map<string, LldClass>()

  for (const svc of serviceNodes) {
    const rawName = nodeName(svc).split('·')[0].trim()
    const baseName = pascal(rawName)
    const className = /(?:Service|Worker|Engine|Generator|Controller|Ingestion|Moderation|Analytics)$/i.test(
      baseName,
    )
      ? baseName
      : `${baseName}Service`

    const svcApis = schema.apis.find(a => a.service === svc.id)
    const svcMethods: LldMethod[] = []
    if (svcApis && svcApis.endpoints.length) {
      for (const ep of svcApis.endpoints.slice(0, 4)) {
        const seg = ep.path.split('/').filter(p => p && !p.startsWith(':') && !p.startsWith('{') && !/^v\d+$/i.test(p)).pop() ?? 'resource'
        const verb = ep.method === 'GET' ? 'get' : ep.method === 'POST' ? 'create' : ep.method === 'DELETE' ? 'delete' : 'update'
        svcMethods.push({
          visibility: '+',
          signature: `${verb}${pascal(seg)}(req: ${pascal(seg)}Request)`,
          returnType: `Promise<${pascal(seg)}Response>`,
        })
      }
    } else {
      const produced = schema.events.filter(e => e.producers.includes(svc.id))
      const consumed = schema.events.filter(e => e.consumers.includes(svc.id))
      for (const ev of produced.slice(0, 2)) {
        svcMethods.push({
          visibility: '+',
          signature: `handle${pascal(ev.name.replace(/Event$/, ''))}(cmd: Command)`,
          returnType: 'Promise<void>',
        })
      }
      for (const ev of consumed.slice(0, 2)) {
        svcMethods.push({
          visibility: '+',
          signature: `on${pascal(ev.name)}(evt: ${ev.name})`,
          returnType: 'Promise<void>',
        })
      }
    }
    if (!svcMethods.length) {
      svcMethods.push(
        { visibility: '+', signature: 'execute(cmd: ServiceCommand)', returnType: 'Promise<Result>' },
        { visibility: '-', signature: 'validateInput(cmd: ServiceCommand)', returnType: 'void' },
      )
    }

    const attrs: LldAttribute[] = []
    const outgoingTargets = links.filter(e => e.source_id === svc.id).map(e => e.target_id)
    const usesRepo = outgoingTargets.find(tid => repoByNodeId.has(tid))
    if (usesRepo) {
      const rCls = repoByNodeId.get(usesRepo)!
      attrs.push({ visibility: '-', name: camel(rCls.name), type: rCls.name })
    }
    if (cacheIfc && outgoingTargets.some(tid => kindOf.get(tid) === 'cache')) {
      attrs.push({ visibility: '-', name: 'cache', type: cacheIfc.name })
    }
    if (storageIfc && outgoingTargets.some(tid => kindOf.get(tid) === 'bucket')) {
      attrs.push({ visibility: '-', name: 'storage', type: storageIfc.name })
    }
    if (eventPubIfc && outgoingTargets.some(tid => kindOf.get(tid) === 'queue')) {
      attrs.push({ visibility: '-', name: 'eventPublisher', type: eventPubIfc.name })
    }
    if (!attrs.length) {
      attrs.push({ visibility: '-', name: 'config', type: 'ServiceConfig' })
    }

    const isWorker = kindOf.get(svc.id) === 'worker'
    const svcCls = addClass({
      name: className,
      stereotype: 'service',
      pattern: isWorker ? 'Worker / Idempotent Consumer' : 'Facade / Dependency Injection',
      module: 'Core Services',
      ownerNodeId: svc.id,
      attributes: attrs,
      methods: svcMethods,
      notes: isWorker
        ? 'Idempotent execution keyed by job/event ID; safe under retries.'
        : 'Stateless horizontal scaling; dependencies injected via interfaces.',
    })
    serviceClassByNodeId.set(svc.id, svcCls)

    if (usesRepo) addRel(svcCls.id, repoByNodeId.get(usesRepo)!.id, 'association', 'persists via')
    if (cacheIfc && outgoingTargets.some(tid => kindOf.get(tid) === 'cache')) {
      addRel(svcCls.id, cacheIfc.id, 'association', 'caches via')
    }
    if (storageIfc && outgoingTargets.some(tid => kindOf.get(tid) === 'bucket')) {
      addRel(svcCls.id, storageIfc.id, 'association', 'stores via')
    }
    if (eventPubIfc && outgoingTargets.some(tid => kindOf.get(tid) === 'queue')) {
      addRel(svcCls.id, eventPubIfc.id, 'association', 'publishes')
    }
    if (gatewayCtrl && links.some(e => gateways.some(g => g.id === e.source_id) && e.target_id === svc.id)) {
      addRel(gatewayCtrl.id, svcCls.id, 'association', 'routes to')
    }
  }

  // Wire service-to-service calls from HLD
  for (const e of links) {
    const srcCls = serviceClassByNodeId.get(e.source_id)
    const dstCls = serviceClassByNodeId.get(e.target_id)
    if (srcCls && dstCls) {
      addRel(srcCls.id, dstCls.id, 'association', 'calls')
    }
  }

  // 7. Domain Entities & Status Enums (from schema tables + IR domain_entities)
  const candidateTables = schema.tables.filter(t => !/_outbox$|_records$/i.test(t.name)).slice(0, 6)
  const entityMap = new Map<string, LldClass>()
  let statusEnumAdded = false

  for (const table of candidateTables) {
    const entityName = pascal(table.name.replace(/s$/, ''))
    const attrs: LldAttribute[] = table.columns.slice(0, 7).map(c => ({
      visibility: '-',
      name: camel(c.name),
      type: c.options ? `${entityName}Status` : tsType(c.native, c.type),
    }))
    const methods: LldMethod[] = [
      { visibility: '+', signature: 'validate()', returnType: 'boolean' },
    ]
    const statusCol = table.columns.find(c => c.options?.length)
    if (statusCol && !statusEnumAdded) {
      statusEnumAdded = true
      const enumCls = addClass({
        name: `${entityName}Status`,
        stereotype: 'enum',
        pattern: 'State Enumeration',
        module: 'Domain Entities & Enums',
        attributes: (statusCol.options ?? ['ACTIVE', 'ARCHIVED']).slice(0, 6).map(v => ({
          visibility: '+',
          name: v.toUpperCase().replace(/[^A-Z0-9]+/g, '_'),
          type: 'enum',
        })),
        methods: [],
        notes: 'Enforces valid lifecycle states for domain transitions.',
      })
      methods.push({ visibility: '+', signature: `transitionTo(next: ${enumCls.name})`, returnType: 'void' })
    }
    const entityCls = addClass({
      name: entityName,
      stereotype: 'entity',
      pattern: 'Domain Entity',
      module: 'Domain Entities & Enums',
      ownerNodeId: table.owner,
      attributes: attrs,
      methods,
      notes: `Owned by ${nodeName(byId.get(table.owner)!)}; immutable ID and timestamps.`,
      proposed: table.proposed,
    })
    entityMap.set(table.name, entityCls)
    const ownerSvc = serviceClassByNodeId.get(table.owner)
    if (ownerSvc) addRel(ownerSvc.id, entityCls.id, 'composition', 'owns')
  }

  // Fallback to IR domain_entities if no blueprint tables matched
  if (!entityMap.size && entities.length) {
    for (const de of entities.slice(0, 5)) {
      const entityCls = addClass({
        name: pascal(de.name),
        stereotype: 'entity',
        pattern: 'Domain Entity',
        module: 'Domain Entities & Enums',
        attributes: [
          { visibility: '-', name: 'id', type: 'UUID' },
          ...de.attributes.slice(0, 5).map(a => ({ visibility: '-' as const, name: camel(a), type: 'string' })),
        ],
        methods: [{ visibility: '+', signature: 'validate()', returnType: 'boolean' }],
        notes: de.relationships.slice(0, 2).join('; ') || 'Core domain entity.',
        proposed: true,
      })
      const firstSvc = [...serviceClassByNodeId.values()][0]
      if (firstSvc) addRel(firstSvc.id, entityCls.id, 'composition', 'manages')
    }
  }

  // Add domain-specific pattern classes (awesome-low-level-design style)
  if (/\b(seatflow|ticket(s|ing)?|event booking|seat hold|seat reservation|venue)\b/i.test(fullText) && !seenNames.has('SeatHoldLockStrategy')) {
    const holdStrategy = addClass({
      name: 'SeatHoldLockStrategy',
      stereotype: 'interface',
      pattern: 'Strategy / Pessimistic + Unique Constraint',
      module: 'Interfaces & Strategies',
      attributes: [],
      methods: [
        { visibility: '+', signature: 'acquireHold(eventId: UUID, seatId: UUID, userId: UUID, ttlSec: number)', returnType: 'Promise<SeatHold>' },
        { visibility: '+', signature: 'releaseExpiredHolds(now: Instant)', returnType: 'Promise<number>' },
      ],
      notes: 'Guarantees zero double booking via PostgreSQL partial unique index on active (event_id, seat_id); Redis TTL only accelerates UI countdowns.',
    })
    const bookingGuard = addClass({
      name: 'BookingIdempotencyGuard',
      stereotype: 'service',
      pattern: 'Idempotency Key / Transactional Outbox',
      module: 'Core Services',
      attributes: [{ visibility: '-', name: 'ttlSeconds', type: 'number' }],
      methods: [{ visibility: '+', signature: 'acquireOrReplay(idempotencyKey: string)', returnType: 'Promise<BookingResult | null>' }],
      notes: 'Prevents duplicate charges and double ticket issuance across payment retries and webhook replays.',
    })
    const bookingSvc = [...serviceClassByNodeId.values()].find(c => /booking|hold/i.test(c.name)) ?? [...serviceClassByNodeId.values()][0]
    if (bookingSvc) {
      addRel(bookingSvc.id, holdStrategy.id, 'association', 'reserves via')
      addRel(bookingSvc.id, bookingGuard.id, 'association', 'guards writes')
    }
    addPattern('Atomic Seat Hold + Unique Constraint', `${holdStrategy.name}`, 'Prevents concurrent double booking under peak on-sale contention.')
    addPattern('Idempotency Key + Outbox', `${bookingGuard.name}`, 'Keeps payment webhooks, booking confirmations, and QR issuance consistent.')
  } else if (/\b(youtube|netflix|video streaming|video platform|transcod\w*|hls|mpeg[- ]?dash)\b/i.test(fullText) && !seenNames.has('MediaPipelineFactory')) {
    const factory = addClass({
      name: 'MediaPipelineFactory',
      stereotype: 'strategy',
      pattern: 'Factory Method',
      module: 'Interfaces & Strategies',
      attributes: [{ visibility: '-', name: 'profiles', type: 'Map<Resolution, CodecConfig>' }],
      methods: [{ visibility: '+', signature: 'createEncoder(format: string)', returnType: 'VideoEncoder' }],
      notes: 'Instantiates HLS/DASH packaging and bitrate encoders per rendition profile.',
    })
    const workerSvc = [...serviceClassByNodeId.values()].find(c => /transcod|worker|packag/i.test(c.name))
    if (workerSvc) addRel(workerSvc.id, factory.id, 'association', 'uses')
    addPattern('Factory Method', `${factory.name}`, 'Selects codec and bitrate rendition pipeline cleanly.')
  } else if (/payment|checkout|order|wallet|ledger/i.test(fullText) && !seenNames.has('IdempotencyGuard')) {
    const guard = addClass({
      name: 'IdempotencyGuard',
      stereotype: 'service',
      pattern: 'Idempotency Key / Lock',
      module: 'Core Services',
      attributes: [{ visibility: '-', name: 'ttlSeconds', type: 'number' }],
      methods: [{ visibility: '+', signature: 'acquireOrReplay(key: string)', returnType: 'Promise<StoredResult | null>' }],
      notes: 'Prevents duplicate charges under network retries and concurrent requests.',
    })
    const firstSvc = [...serviceClassByNodeId.values()][0]
    if (firstSvc) addRel(firstSvc.id, guard.id, 'association', 'guards writes')
    addPattern('Idempotency Key', `${guard.name}`, 'Guarantees exactly-once financial side effects.')
  } else if (/dating|tinder|match|geo|uber/i.test(fullText) && !seenNames.has('MatchingStrategy')) {
    const strat = addClass({
      name: 'MatchingStrategy',
      stereotype: 'interface',
      pattern: 'Strategy',
      module: 'Interfaces & Strategies',
      attributes: [],
      methods: [{ visibility: '+', signature: 'rankCandidates(userId: UUID, radiusKm: number)', returnType: 'Promise<Candidate[]>' }],
      notes: 'Allows swapping geospatial H3/Redis-Geo filtering and ML ranking strategies.',
    })
    const matchSvc = [...serviceClassByNodeId.values()].find(c => /match|discover/i.test(c.name))
    if (matchSvc) addRel(matchSvc.id, strat.id, 'association', 'ranks via')
    addPattern('Strategy (Candidate Ranking)', `${strat.name}`, 'Isolates proximity filtering and scoring algorithms.')
  }

  addPattern(
    'Repository Pattern',
    `${[...repoByNodeId.values()].map(r => r.name).join(', ') || 'Data Repositories'}`,
    'Isolates SQL/NoSQL persistence, connection pooling, and transactions from business logic.',
  )

  const solidNotes = [
    'Single Responsibility: Controllers dispatch/validate, Services orchestrate business rules, Repositories own persistence.',
    'Dependency Inversion: Services depend on interfaces (CacheStrategy, ObjectStorageProvider, DomainEventPublisher) rather than concrete SDKs.',
    'Concurrency & Safety: Repositories use parameterized queries + optimistic version checks; workers execute idempotently.',
  ]

  return { classes, relations, patterns, solidNotes }
}
