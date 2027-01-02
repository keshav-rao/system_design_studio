import { ArrowRight, BookOpen, Boxes, Globe, Globe2, Lock, Sparkles } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { api } from './api/client'
import './results-views.css'
import { AdvisorPanel } from './advisor/AdvisorPanel'
import { AgentPanel } from './agent/AgentPanel'
import type { AgentSource } from './agent/package'
import { CostPanel } from './cost/CostPanel'
import { cleanSettings, type CostSettings } from './cost/model'
import { useCost } from './cost/useCost'
import { toDiagramEdge, toDiagramNode } from './diagram/canvas'
import type { DiagramEdge, DiagramNode } from './diagram/model'
import { applyEdits, cleanEdits, type Content, type Edits } from './schema/edits'
import { fromDocument } from './project/canvasDocument'
import { ArchitectureDiagram } from './diagram/ArchitectureDiagram'
import { buildSchema } from './schema/schemaModel'
import { FlowsView } from './schema/FlowsView'
import { SchemaView } from './schema/SchemaView'
import { LldView } from './lld/LldView'
import { WorkflowView } from './workflow/WorkflowView'
import type { DesignVersionResponse, ProjectResponse } from './types/api'

type Props = { design: DesignVersionResponse; readOnly?: boolean; onCanvas: (design: DesignVersionResponse, project?: ProjectResponse | null) => void; onBack: (project?: ProjectResponse | null) => void }
export function ArchitectureResults({ design, readOnly = false, onCanvas, onBack }: Props) {
  const [currentDesign, setCurrentDesign] = useState(design)
  const [tab, setTab] = useState<'business'|'workflow'|'architecture'|'lld'|'schema'|'flows'|'details'|'deployment'|'approaches'|'cost'|'sources'|'advisor'|'agent'>('business')
  useEffect(() => {
    setCurrentDesign(design)
    void api.getLatestDesign(design.project_id).then(latest => {
      if (latest.version_number > design.version_number) setCurrentDesign(latest)
    }).catch(() => undefined)
  }, [design])
  const isFoodDelivery = /\b(foodfleet|food\s+delivery|restaurant|delivery\s+partner|swiggy|doordash)\b/i.test(`${currentDesign.title} ${currentDesign.summary}`)
  const isTicketing = !isFoodDelivery && /\b(seatflow|ticket(s|ing)?|event booking|seat reservation|venue|double booking|qr[- ]?code ticket)\b/i.test(`${currentDesign.title} ${currentDesign.summary}`)
  const isSocial = !isFoodDelivery && !isTicketing && /\b(dating|tinder|swipe|match|social network)\b/i.test(`${currentDesign.title} ${currentDesign.summary}`)
  const isVideo = !isFoodDelivery && !isTicketing && /\b(video streaming|youtube|transcod\w*|hls|mpeg[- ]?dash|playback session)\b/i.test(`${currentDesign.title} ${currentDesign.summary}`)
  const sourceList = currentDesign.evidence_links ?? []
  const nameOf = (id: string) => currentDesign.nodes.find(n => n.id === id)?.label || currentDesign.nodes.find(n => n.id === id)?.slug || id
  const regions = currentDesign.requirements.regions || 1
  // The project's own words tell an undivided application what it stores.
  const [project, setProject] = useState<ProjectResponse | null>(null)
  const brief = project ? `${project.name} ${project.description ?? ''}` : ''
  useEffect(() => {
    let live = true
    setProject(null)
    void api.getProject(currentDesign.project_id).then(project => {
      if (live && project) setProject(project)
    }).catch(() => undefined)
    return () => { live = false }
  }, [currentDesign.project_id])
  const schema = useMemo(() => buildSchema(currentDesign.nodes, currentDesign.edges, {
    context: `${currentDesign.title} ${brief}`, entities: currentDesign.architecture_ir?.domain_entities ?? [],
  }), [currentDesign, brief])
  // Edits made on the canvas are newer than the generated design, so they are what gets built by default.
  const [canvasSource, setCanvasSource] = useState<{ name: string; nodes: DiagramNode[]; edges: DiagramEdge[]; edits: Edits; cost?: CostSettings } | null>(null)
  const [useDesign, setUseDesign] = useState(false)
  const [canvasReady, setCanvasReady] = useState(false)
  useEffect(() => {
    let live = true
    setCanvasSource(null); setCanvasReady(false)
    void api.getCanvas(currentDesign.project_id).then(c => {
      const doc = fromDocument(c.document)
      if (live) setCanvasSource({ name: c.name, nodes: doc.nodes.map(n => ({ ...toDiagramNode(n), rationale: n.data.description })), edges: doc.edges.map(toDiagramEdge), edits: doc.view.edits ?? {}, cost: doc.view.cost })
    }).catch(() => undefined).finally(() => { if (live) setCanvasReady(true) })
    return () => { live = false }
  }, [currentDesign.project_id])
  // Choices made here win; otherwise those saved with the project's canvas.
  const costKey = `system-design-studio-cost-${currentDesign.project_id}`
  const [ownCost, setOwnCost] = useState<CostSettings | null>(null)
  useEffect(() => { try { const t = localStorage.getItem(costKey); setOwnCost(t ? cleanSettings(JSON.parse(t)) : null) } catch { setOwnCost(null) } }, [costKey])
  const costSettings = useMemo<CostSettings>(() => ({
    ...(ownCost ?? canvasSource?.cost), users: currentDesign.requirements.expected_users ?? undefined, availability: currentDesign.requirements.availability_target ?? undefined,
  }), [ownCost, canvasSource, currentDesign])
  const chooseCost = (c: CostSettings) => { setOwnCost(c); try { localStorage.setItem(costKey, JSON.stringify(c)) } catch { /* private browsing: kept until the page closes */ } }
  // Workflow edits made here persist in localStorage and sync with the saved canvas when available.
  const editsKey = `system-design-studio-edits-${currentDesign.project_id}`
  const [ownEdits, setOwnEdits] = useState<Edits>({})
  useEffect(() => {
    try {
      const raw = localStorage.getItem(editsKey)
      setOwnEdits(raw ? cleanEdits(JSON.parse(raw)) : {})
    } catch { setOwnEdits({}) }
  }, [editsKey])
  const mergedEdits = useMemo<Edits>(() => ({ ...(canvasSource?.edits ?? {}), ...ownEdits }), [canvasSource, ownEdits])
  const persistWorkflowEdits = (updater: (prev: Edits) => Edits) => {
    setOwnEdits(prev => {
      const base = { ...(canvasSource?.edits ?? {}), ...prev }
      const next = cleanEdits(updater(base))
      try { localStorage.setItem(editsKey, JSON.stringify(next)) } catch { /* private browsing */ }
      return next
    })
  }
  const onWorkflowEdit = (id: string, content: Content | null) =>
    persistWorkflowEdits(prev => ({ ...prev, [id]: content }))
  const onWorkflowResetId = (id: string) =>
    persistWorkflowEdits(prev => { const { [id]: _, ...rest } = prev; return rest })
  const onWorkflowResetAll = () =>
    persistWorkflowEdits(prev => Object.fromEntries(
      Object.entries(prev).filter(([id, c]) => !(id.startsWith('wf:') || (c !== null && c.kind === 'workflow'))),
    ))
  const cost = useCost(tab === 'cost' && canvasReady ? currentDesign.nodes : null, costSettings)
  const agentSource = useMemo<AgentSource | null>(() => {
    if (!canvasReady) return null
    const own = canvasSource && !useDesign ? canvasSource : null
    const base = { version: currentDesign.version_number, brief: project?.description ?? '', summary: currentDesign.summary, requirements: { ...currentDesign.requirements }, assumptions: currentDesign.assumptions, openQuestions: currentDesign.open_questions, alternatives: currentDesign.alternatives_considered, issues: currentDesign.validation_issues }
    return own
      ? { ...base, name: own.name, title: own.name, nodes: own.nodes, edges: own.edges, schema: applyEdits(buildSchema(own.nodes, own.edges, { context: `${own.name} ${brief}` }), own.edits, own.nodes) }
      : { ...base, name: project?.name ?? currentDesign.title, title: currentDesign.title, nodes: currentDesign.nodes, edges: currentDesign.edges, schema }
  }, [canvasReady, canvasSource, useDesign, currentDesign, project, brief, schema])
  const connectionsFor = (id: string) => currentDesign.edges.filter(e => e.source_id === id || e.target_id === id).map(e => `${e.source_id === id ? '→' : '←'} ${nameOf(e.source_id === id ? e.target_id : e.source_id)}${e.label || e.protocol ? ` · ${e.label || e.protocol}` : ''}`)
  const detailGroups = [
    { title: '1. Client & edge layer', description: 'User clients split static asset and media delivery from API requests. Edge caching keeps static content close to users; the gateway routes backend calls.', nodes: currentDesign.nodes.filter(n => ['client','edge','gateway'].includes(n.layer) && !/websocket/i.test(n.label || n.slug)) },
    { title: '2. Core domain services', description: 'Each service owns a business capability and can scale independently. The gateway routes authenticated requests to the relevant domain boundary.', nodes: currentDesign.nodes.filter(n => ['application','security'].includes(n.layer)) },
    { title: '3. Messaging & real-time infrastructure', description: 'The event broker fans domain events out to independent consumers. The WebSocket gateway holds live connections; message history is persisted before delivery acknowledgement.', nodes: currentDesign.nodes.filter(n => n.layer === 'async' || /websocket|message store/i.test(`${n.label} ${n.slug}`)) },
    { title: '4. Data & storage layer', description: 'Use each store for the workload it serves: relational records, geospatial lookup, cache, media objects, and conversation history. Keep an explicit source of truth for each entity.', nodes: currentDesign.nodes.filter(n => ['data','storage'].includes(n.layer)) },
    { title: '5. External services', description: 'External providers receive outbound work through application services, with retries and delivery status handled by the notification path.', nodes: currentDesign.nodes.filter(n => n.layer === 'infra' || /FCM|APNs/i.test(n.label || '')) },
  ].filter(group => group.nodes.length)
  const postgres = currentDesign.nodes.find(n => /postgres/i.test(`${n.label} ${n.slug}`))
  const postgresWriters = postgres ? new Set(currentDesign.edges.filter(e => e.target_id === postgres.id).map(e => e.source_id)) : new Set<string>()
  const eventBroker = currentDesign.nodes.find(n => /event broker/i.test(n.label || ''))
  const eventConsumers = eventBroker ? currentDesign.edges.filter(e => e.source_id === eventBroker.id).map(e => nameOf(e.target_id)) : []
  const scale = currentDesign.requirements.expected_users || 10000
  const recommendation = scale >= 1000000 ? 'Use bounded service domains with async event processing and explicit scaling limits' : scale >= 100000 ? 'Begin with a modular core and extract independently scaling workloads as measured load requires' : 'Start with a modular monolith and a managed relational database'
  const effectiveReadOnly = readOnly || (project?.access_role === 'viewer')
  return <main className="architecture-page"><header className="results-header"><button className="text-action" onClick={()=>onBack(project)}>← {effectiveReadOnly ? 'Library' : 'Questions'}</button><div><span className="brand-mark"><Boxes size={17}/></span><b>{currentDesign.title}</b>{project?.is_public ? <span className="public-badge"><Globe size={11}/> Public</span> : project ? <span className="private-badge"><Lock size={11}/> Private</span> : null}{effectiveReadOnly && <span className="readonly-chip"><Lock size={11}/> View only{project?.owner_username ? ` · @${project.owner_username}` : ''}</span>}</div><button className="button button-secondary button-small" onClick={()=>onCanvas(currentDesign, project)}>{effectiveReadOnly ? 'View canvas' : 'Open editable canvas'} <ArrowRight size={14}/></button></header>
    <section className="results-hero"><div className="section-kicker">ARCHITECTURE PROPOSAL · VERSION {currentDesign.version_number}</div><h1>{currentDesign.title}</h1><p>{currentDesign.summary}</p><div className="results-metrics"><span>{currentDesign.nodes.length} components</span><span>{currentDesign.edges.length} connections</span><span>{regions > 1 ? `${regions} regions` : 'Single region starting point'}</span></div></section>
    <nav className="results-tabs">{([['business','Business view'],['workflow','App workflow'],['architecture','Technical HLD'],['lld','Technical LLD'],['schema','Data & contracts'],['flows','Operation flows'],['details','Architecture details'],['deployment','Deployment'],['approaches','Approaches'],['cost','Approx. cost'],['sources','Sources'],['advisor','Ask Advisor'],['agent','Agent']] as const).map(([id,label])=><button className={tab===id?'active':''} key={id} onClick={()=>setTab(id)}>{label}</button>)}</nav>
    {tab==='business'&&<section className="result-panel business-view"><div className="section-kicker">BUSINESS ARCHITECTURE · SAME DESIGN VERSION {currentDesign.version_number}</div><h2>What people do and what the platform does</h2><p className="result-muted">This view explains the product behavior in everyday terms. Each stage is supported by the same saved architecture shown in Technical HLD and Operation flows.</p>{(isFoodDelivery?[
      {title:'Customers discover restaurants and place orders',copy:'A customer searches nearby restaurants, browses menus, builds a cart with coupons, and submits an idempotent order with payment.',covers:['restaurant','menu','search','cart','order','payment']},
      {title:'Kitchens prepare and couriers claim deliveries safely',copy:'The restaurant accepts the order and updates prep status. Nearby delivery partners are assigned atomically so two couriers cannot claim the same order.',covers:['dispatch','delivery','redis','postgres','kafka']},
      {title:'Customers track delivery live and review',copy:'Live GPS coordinates stream over WebSockets until proof of delivery is captured. Customers receive updates and leave ratings.',covers:['tracking','websocket','notification','review','admin']},
    ]:isTicketing?[
      {title:'Customers discover events and view seating',copy:'A customer searches or filters concerts, sports, or conferences and opens an interactive seat map showing real-time availability.',covers:['event','search','venue','seat','websocket']},
      {title:'Seats are held atomically and paid idempotently',copy:'Selecting seats creates a temporary hold backed by database uniqueness constraints so two people cannot book the same seat. Payment uses idempotency keys and webhooks.',covers:['booking','hold','payment','redis','postgres']},
      {title:'Digital QR tickets are issued and verified',copy:'Confirmed bookings emit events that generate unique QR tickets and send email, SMS, or push alerts. Venue scanners perform atomic single-use check-in.',covers:['ticket','qr','notification','organizer','analytics']},
    ]:isVideo?[
      {title:'Creators publish a video',copy:'A creator starts an upload. The platform stores the original privately, reviews it, prepares playback versions, and publishes it when processing succeeds.',covers:['upload service','moderation','transcod','packaging','published']},
      {title:'Viewers find and watch',copy:'A viewer searches or browses recommendations, requests a video, and receives access only after account and content rules are checked. Video playback is delivered close to the viewer.',covers:['search','recommend','playback','entitlement','cdn']},
      {title:'The service learns and responds',copy:'Viewing, likes, and comments update creator metrics and recommendations. Live activity and notifications continue independently of video processing.',covers:['analytics','ingestion','social','notification','websocket']},
    ]:isSocial?[
      {title:'People create a profile',copy:'A person creates an account and adds profile information and preferences.',covers:['auth','profile']},
      {title:'People discover and connect',copy:'The product recommends relevant people, records a swipe, and creates a connection after mutual interest.',covers:['discovery','swipe','matching','event']},
      {title:'People continue the conversation',copy:'Matched people exchange messages; the system stores them and alerts the recipient when needed.',covers:['chat','message','notification']},
    ]:[
      {title:'A customer makes a request',copy:'The product receives a request, checks access and business rules, and returns the relevant result.',covers:['client','gateway','application']},
      {title:'The platform keeps the work reliable',copy:'Durable changes are saved, repeatable reads may use a cache, and slow work can continue in the background.',covers:['database','cache','queue','async']},
      {title:'The product improves over time',copy:'Operational signals and user activity can guide service health, reporting, and future product improvements.',covers:['analytics','observability','monitoring']},
    ]).map((stage,index)=>{const present=currentDesign.nodes.filter(n=>stage.covers.some(term=>`${n.slug} ${n.label}`.toLowerCase().includes(term))).map(n=>n.label||n.slug);return <article className="business-stage" key={stage.title}><span>0{index+1}</span><div><h3>{stage.title}</h3><p>{stage.copy}</p><small>Architecture coverage: {present.length?present.join(' · '):'Not explicitly represented in this proposal'}</small></div></article>})}<div className="business-note"><b>How to read this:</b> Product steps are a plain-language summary; the technical and operation views expose the services, stores, and connection payloads that implement them.</div></section>}
    {tab==='architecture'&&<section className="result-panel"><div className="panel-title"><div><span className="section-kicker">TECHNICAL HIGH-LEVEL DESIGN</span><h2>Services, stores, and technologies</h2></div></div><p className="result-muted">The graph and connection register below come from this version’s architecture data. Store descriptions distinguish authoritative records from caches and rebuildable projections.</p><ArchitectureDiagram title={currentDesign.title} version={currentDesign.version_number} nodes={currentDesign.nodes} edges={currentDesign.edges} schema={schema}/><div className="component-list">{currentDesign.nodes.map(n=><article key={n.id}><b>{n.label||n.slug}</b><span>{n.rationale||n.slug}</span><small>{n.layer} · technology: {n.slug} · {n.assumptions?.length?`Assumption: ${n.assumptions.join('; ')}`:'proposed'}</small></article>)}</div></section>}
    {tab==='workflow'&&<WorkflowView title={currentDesign.title} version={currentDesign.version_number} nodes={currentDesign.nodes} edges={currentDesign.edges} schema={schema} edits={mergedEdits} onEdit={onWorkflowEdit} onResetId={onWorkflowResetId} onResetAll={onWorkflowResetAll} onOpenCanvas={()=>onCanvas(currentDesign)}/>}
    {tab==='lld'&&<LldView title={currentDesign.title} version={currentDesign.version_number} nodes={currentDesign.nodes} edges={currentDesign.edges} schema={schema} entities={currentDesign.architecture_ir?.domain_entities ?? []} edits={canvasSource?.edits}/>}
    {tab==='schema'&&<SchemaView title={currentDesign.title} version={currentDesign.version_number} nodes={currentDesign.nodes} schema={schema}/>}
    {tab==='details'&&<section className="result-panel architecture-details"><div className="section-kicker">ARCHITECTURE WALKTHROUGH</div><h2>What each layer does</h2><p className="result-muted">Responsibilities and connections below are derived from this generated design version. Treat unconfirmed behavior as a design assumption.</p>{detailGroups.map(group=><section className="detail-layer" key={group.title}><div className="detail-layer-heading"><h3>{group.title}</h3><p>{group.description}</p></div><div className="detail-component-grid">{group.nodes.map(n=><article key={n.id}><div><b>{n.label||n.slug}</b><code>{n.slug}</code></div><p>{n.rationale||'Responsibility should be confirmed during implementation.'}</p><small>Connects {connectionsFor(n.id).length ? connectionsFor(n.id).join('  ·  ') : 'not shown in this diagram'}</small></article>)}</div></section>)}<section className="detail-layer key-takeaways"><h3>Key architectural takeaways</h3><div className="takeaway-grid"><article><b>Domain boundaries</b><p>{currentDesign.nodes.filter(n=>n.layer==='application').length} separately labeled application services are shown. Their independent deployment and data ownership should be enforced by implementation boundaries.</p></article>{eventBroker&&<article><b>Event-driven work</b><p>{eventBroker.label} publishes to {eventConsumers.length ? eventConsumers.join(', ') : 'no connected consumers in this diagram'}. Durable writes should use an outbox or equivalent so database updates and event delivery cannot silently diverge.</p></article>}<article><b>Purpose-specific storage</b><p>{currentDesign.nodes.filter(n=>['data','storage'].includes(n.layer)).map(n=>n.label||n.slug).join(', ') || 'One primary data store'} are separated by workload to support the design's read, media, or messaging patterns.</p></article>{postgres&&<article><b>Database ownership</b><p>{postgresWriters.size} service boundaries connect to {postgres.label||postgres.slug}: {Array.from(postgresWriters).map(nameOf).join(', ')||'none explicitly shown'}. Treat each as the owner of a bounded schema, block cross-schema writes, and split physical clusters only when scale evidence justifies it.</p></article>}</div></section></section>}
    {tab==='flows'&&<FlowsView title={currentDesign.title} version={currentDesign.version_number} nodes={currentDesign.nodes} edges={currentDesign.edges} schema={schema}/>}
    {tab==='deployment'&&<section className="result-panel"><div className="section-kicker">DEPLOYMENT TOPOLOGY</div><h2>{regions>1?'Multi-region service layout':'Single-region launch layout'}</h2><p className="result-muted">Deployment view inferred from the selected region requirement. Failover behavior and data replication policy still need explicit validation.</p><div className="deployment-diagram"><div className="deploy-global">Global DNS / edge routing</div><div className="deploy-regions">{Array.from({length:Math.min(Math.max(regions,1),3)},(_,i)=><article key={i}><b>{regions>1?`Cloud region ${i+1}${i===0?' · primary':''}`:'Primary cloud region'}</b><span>Regional load balancer</span><span>Application service replicas</span><span>{i===0?'Primary database':'Replica / regional data store'}</span></article>)}</div><div className="deploy-note">{regions>1?'Cross-region replication and failover must be designed for the chosen consistency model.':'Add a second region only when availability, residency, or latency requirements justify the extra operational cost.'}</div></div></section>}    {tab==='approaches'&&<section className="result-panel"><div className="section-kicker">DECISIONS & TRADE-OFFS</div><h2>Recommended starting approach</h2><div className="approach-grid"><article className="approach-feature"><Sparkles size={17}/><h3>{recommendation}</h3><p>{currentDesign.summary}</p><small>Scale-based starting guidance. Revisit with measured traffic, team capacity, and operational targets.</small></article>{(currentDesign.alternatives_considered||[]).map((a,i)=><article key={i}><span className="section-kicker">ALTERNATIVE {i+1}</span><h3>{a.considered_against}</h3><p>{a.rationale}</p><small>Compared with {a.component_slug}</small></article>)}</div>{currentDesign.assumptions?.length>0&&<div className="assumption-box"><b>Assumptions to validate</b>{currentDesign.assumptions.map(a=><span key={a}>• {a}</span>)}</div>}</section>}
    {tab==='cost'&&<section className="result-panel"><div className="section-kicker">INFRASTRUCTURE COST INTELLIGENCE</div><h2>Approximate cost</h2><CostPanel report={cost.report} error={cost.error} loading={cost.loading} onRetry={cost.retry} settings={costSettings} onChange={chooseCost} empty={!currentDesign.nodes.length}/></section>}
    {tab==='advisor'&&<section className="result-panel"><div className="section-kicker">CONTEXT-AWARE RAG ADVISOR</div><h2>Ask about this architecture</h2><p className="result-muted">Query System Design Primer and the knowledge base with full awareness of your project’s traffic, components, and prior conversation memory.</p><AdvisorPanel projectId={currentDesign.project_id} versionNumber={currentDesign.version_number}/></section>}
    {tab==='agent'&&<section className="result-panel"><div className="section-kicker">BUILD WITH AI</div><h2>Agent</h2>{canvasSource&&<div className="sheet-tabs" role="tablist"><button role="tab" aria-selected={!useDesign} className={useDesign?'':'active'} onClick={()=>setUseDesign(false)}>Your saved canvas</button><button role="tab" aria-selected={useDesign} className={useDesign?'active':''} onClick={()=>setUseDesign(true)}>Design version {currentDesign.version_number}</button></div>}{agentSource?<AgentPanel source={agentSource} origin={canvasSource&&!useDesign?'your saved canvas':`design version ${currentDesign.version_number}`}/>:<p className="result-muted">Loading your project…</p>}</section>}
    {tab==='sources'&&<section className="result-panel"><div className="section-kicker">EVIDENCE & TRACEABILITY</div><h2>Sources used for this proposal</h2><p className="result-muted">Each citation shows its source title, indexed knowledge collection, section, and retrieved excerpt. These are evidence references, separate from the model that generated the proposal.</p>{sourceList.length ? <div className="source-list">{sourceList.map((s,i)=><article key={s.id||s.chunk_id||i}><BookOpen size={17}/><div><b>{s.source_title}</b><span>{s.collection}{s.section_path?` · ${s.section_path}`:''}</span><p>{s.snippet}</p><small>Relevance {Math.round(s.relevance_score*100)}% · Indexed collection: {s.collection}{s.source_id?` · Source ID: ${s.source_id}`:''}</small></div></article>)}</div>:<div className="source-empty"><Globe2 size={19}/><div><b>No indexed source citations were returned for this version.</b><span>Recommendations shown here come from the project brief and architecture planner. No external provider attribution has been inferred.</span></div></div>}{currentDesign.adrs?.map(d=><article className="adr-card" key={d.id}><b>{d.title}</b><p>{d.rationale}</p><small>Selected: {d.selected_candidate_name}</small></article>)}</section>}
    <footer className="results-footer">System Design Studio creates a reviewable proposal. Validate assumptions, requirements, and operational limits before implementation.</footer>
  </main>
}
