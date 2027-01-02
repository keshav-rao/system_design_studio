import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  addEdge, Background, BackgroundVariant, Controls, MiniMap, ReactFlow,
  ReactFlowProvider, useEdgesState, useNodesState, useReactFlow,
  type Connection, type Edge, type Node, type NodeChange,
} from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import {
  ArrowRight, Bot, Coins, Boxes, Check, Table2, Undo2, Redo2, ChevronDown,
  CircleHelp, Cloud, Download, FileCode, FileImage, FileJson, FolderOpen, Globe, Lock, LogOut, Save,
  LayoutTemplate, LoaderCircle, Menu, Minus,
  MousePointer2, Plus, Search, Send, Share2, Sparkles,
  SquareDashedMousePointer, Upload, User, WandSparkles, X,
} from 'lucide-react'
import { api } from './api/client'
import type { ComponentItem } from './types/catalog'
import { ARCH_TEMPLATES, type ArchTemplate } from './data/archTemplates'
import { DiscoveryFlow } from './DiscoveryFlow'
import { ArchitectureResults } from './ArchitectureResults'
import type { DesignVersionResponse, ProjectResponse, UserResponse } from './types/api'
import { AuthGate } from './auth/AuthGate'
import { ShareModal } from './project/ShareModal'
import { loadShapeLibrary } from './diagram/assets'
import { type BoardView, blankDiagram, fingerprint, fromDocument, hasUnsavedChanges, toDocument, type Diagram } from './project/canvasDocument'
import { cloneCanvasSnapshot, createCanvasHistory, pushCanvasHistory, stepRedo, stepUndo, type CanvasHistoryState, type CanvasSnapshot } from './project/canvasHistory'
import { AgentPanel } from './agent/AgentPanel'
import { CostPanel } from './cost/CostPanel'
import { current as costColumn, moneyIn, type CostSettings } from './cost/model'
import { useCost } from './cost/useCost'
import { boardSvg, type Board } from './schema/board'
import { BoxEditor } from './project/BoxEditor'
import { cleanEdits, type AddKind, type Edits } from './schema/edits'
import { boardNodeTypes, isBoardId, useBoard } from './project/useBoard'
import { MyProjects } from './project/MyProjects'
import { ConflictDialog, UnsavedDialog } from './project/SaveDialogs'
import { NodeSchemaPanel } from './schema/SchemaPanels'
import { buildSchema } from './schema/schemaModel'
import { arrange, ComponentLogo, EDGE_STYLE, isArranged, NodeCard, relabel, RoutedEdgeView, CostTags, EdgeNumbers, toDiagramEdge, toDiagramNode, type SketchNode } from './diagram/canvas'
import { downloadBlob, fileSlug, renderDiagram, renderHtmlReport, svgToJpg, svgToPng } from './diagram/svg'
import type { LldModel } from './lld/lldModel'
import { renderLldDiagram } from './lld/lldSvg'
import type { WorkflowModel } from './workflow/workflowModel'
import { renderWorkflowDiagram } from './workflow/workflowSvg'

import { buildProjectRoute, parseRoute, type AppPage } from './routing'

type Page = AppPage
const initialRouteOf = () => parseRoute(window.location.pathname)
const pageOf = (): Page => initialRouteOf().page
const STORE = 'system-design-studio'
type PaletteItem = { slug: string; name: string; category: string; description: string; color: string; config?: Record<string, unknown> }
const PAGE_SIZE = 80
const NO_VIEW: BoardView = {}
const NO_COST: CostSettings = {}

const COLORS: Record<string, string> = {
  cdn: '#a78bfa', gateway: '#60a5fa', compute: '#38bdf8', database: '#34d399',
  cache: '#fbbf24', queue: '#fb923c', streaming: '#f87171', storage: '#2dd4bf',
  auth: '#c084fc', search: '#818cf8', observability: '#94a3b8', analytics: '#e879f9',
  network: '#60a5fa', service: '#38bdf8', cloud: '#a78bfa', default: '#62a5ff',
}
const FALLBACK: PaletteItem[] = [
  ['cloudflare-cdn','Cloudflare CDN','cdn'],['kong-api-gateway','API Gateway','gateway'],['fastapi-app-server','Application Service','compute'],
  ['postgresql','PostgreSQL','database'],['redis-cache','Redis Cache','cache'],['apache-kafka','Kafka','queue'],
  ['celery-worker','Background Worker','compute'],['s3-object-storage','Object Storage','storage'],['elasticsearch','Search Engine','search'],
  ['websocket-gateway','WebSocket Gateway','gateway'],['oauth2-provider','Identity Provider','auth'],['prometheus','Metrics','observability'],
  ['load-balancer','Load Balancer','network'],['mongodb','MongoDB','database'],['rabbitmq','RabbitMQ','queue'],
  ['clickhouse','Analytics Database','analytics'],['mobile-app','Mobile App','default'],['web-client','Web Client','default'],
  ['notification-service','Notifications','service'],['payment-provider','Payment Provider','service'],['dns','DNS','network'],
  ['firewall','Firewall','network'],['kubernetes','Kubernetes','cloud'],['docker','Container','cloud'],
  ['mysql','MySQL','database'],['dynamodb','DynamoDB','database'],['memcached','Memcached','cache'],['sqs','Message Queue','queue'],
].map(([slug,name,category]) => ({ slug, name, category, description: `${name} infrastructure component`, color: COLORS[category] ?? COLORS.default }))

const TEMPLATE_CARDS = [
  { id:'ecommerce', title:'E-commerce platform', desc:'Catalog, orders, payments, inventory with CDN and cache.', icon:'🛍️', badge:'POPULAR' },
  { id:'url-shortener', title:'URL shortener', desc:'Hash service, redirect, and high-throughput mapping store.', icon:'🔗', badge:'SIMPLE' },
  { id:'video-streaming', title:'Video streaming', desc:'Upload, transcode, CDN delivery, and metadata store.', icon:'▶️', badge:'COMPLEX' },
]

function readSaved(): Diagram | null {
  try { const raw = localStorage.getItem(`${STORE}-diagram`) ?? localStorage.getItem('system-sketcher-diagram'); return raw ? JSON.parse(raw) as Diagram : null } catch { return null }
}
function readSavedDesign(): DesignVersionResponse | null {
  try { const raw = localStorage.getItem(`${STORE}-design`) ?? localStorage.getItem('system-sketcher-design'); return raw ? JSON.parse(raw) as DesignVersionResponse : null } catch { return null }
}
function readLocalWorkflowEdits(projectId?: string): Edits {
  if (!projectId) return {}
  try {
    const raw = localStorage.getItem(`${STORE}-edits-${projectId}`)
    if (!raw) return {}
    const parsed = cleanEdits(JSON.parse(raw))
    return Object.fromEntries(Object.entries(parsed).filter(([id, c]) => id.startsWith('wf:') || (c !== null && c.kind === 'workflow')))
  } catch { return {} }
}
function templateToDiagram(template: ArchTemplate, displayName: string): Diagram {
  const nodes = template.nodes.map((n, i) => ({
    id:n.id, type:'sketch', position:n.position ?? { x:80 + (i % 3) * 260, y:70 + Math.floor(i / 3) * 170 },
    data:{ label:n.label ?? n.slug.split('-').join(' '), slug:n.slug, category:n.category, layer:n.layer, replicas:n.replicas, config:n.config, description:n.rationale ?? undefined, color:COLORS[n.category] ?? COLORS.default },
  })) as SketchNode[]
  const edges = template.edges.map((e, i) => ({ id:`edge-${i}`, source:e.source_id, target:e.target_id,
    ...EDGE_STYLE, label:e.label ?? undefined, data:{protocol:e.protocol},
  })) as Edge[]
  return { name:displayName, nodes, edges, updated:new Date().toISOString() }
}
const EMPTY_BOARD: Board = { frames: [], boxes: [], links: [], width: 0, height: 0 }
async function composeBoardSvg(diagram: Diagram, board: Board | null, moved: Record<string, { x: number; y: number }>, lldBoard: Board | null, wfBoard: Board | null = null) {
  const architecture = await renderDiagram(diagram.name, diagram.nodes.map(toDiagramNode), diagram.edges.map(toDiagramEdge), diagram.designVersion)
  return (board?.boxes.length || lldBoard?.boxes.length || wfBoard?.boxes.length) ? boardSvg(architecture, board ?? EMPTY_BOARD, moved, lldBoard, wfBoard) : architecture
}
async function toPng(diagram: Diagram, board: Board | null, moved: Record<string, { x: number; y: number }>, lldBoard: Board | null = null, wfBoard: Board | null = null) {
  const svg = await composeBoardSvg(diagram, board, moved, lldBoard, wfBoard)
  downloadBlob(await svgToPng(svg), `${fileSlug(diagram.name)}.png`)
}
async function toJpg(diagram: Diagram, board: Board | null, moved: Record<string, { x: number; y: number }>, lldBoard: Board | null = null, wfBoard: Board | null = null) {
  const svg = await composeBoardSvg(diagram, board, moved, lldBoard, wfBoard)
  downloadBlob(await svgToJpg(svg), `${fileSlug(diagram.name)}.jpg`)
}
async function toHtml(diagram: Diagram, lld: LldModel, workflow?: WorkflowModel) {
  const version = diagram.designVersion ?? 1
  const flows = workflow?.flows ?? []
  const isTicketing = /\b(seatflow|ticket(?:s|ing)?|event\s+booking|seat\s+hold|venue)\b/i.test(
    `${diagram.name} ${diagram.nodes.map(n => n.data.label).join(' ')}`,
  )
  // Order core domain workflow ahead of login flow in HTML exports so the primary journey leads.
  const orderedFlows = flows.length > 1 ? [flows[1], flows[0], ...flows.slice(2)] : flows
  const [architectureSvg, lldSvg, ...renderedFlows] = await Promise.all([
    renderDiagram(diagram.name, diagram.nodes.map(toDiagramNode), diagram.edges.map(toDiagramEdge), version),
    renderLldDiagram(lld, { title: diagram.name, version }),
    ...orderedFlows.map(flow => renderWorkflowDiagram(flow, { title: diagram.name, version })),
  ])
  const workflowSvgs = orderedFlows.map((flow, i) => ({
    title: flow.title,
    description: flow.description,
    svg: renderedFlows[i],
  }))
  const html = renderHtmlReport({
    title: diagram.name,
    version,
    lldSvg,
    architectureSvg,
    workflowSvgs,
    ...(isTicketing ? {
      sagaNotes: {
        title: 'Booking & Payment Saga State Machine',
        states: ['PENDING', 'SEAT_HELD', 'PAYMENT_PENDING', 'CONFIRMED', 'TICKET_ISSUED (or FAILED / EXPIRED → RELEASE_HOLD)'],
        rules: [
          ['When does a booking become confirmed?', 'Only inside an atomic PostgreSQL transaction after payment capture succeeds AND the SeatHold is still active or atomically re-acquired.'],
          ['Does payment authorize before capture?', 'Yes: PaymentIntent is authorized during checkout and captured once seat validity is re-checked, avoiding charging for expired seats.'],
          ['What if payment succeeds after hold expiry?', 'The booking is NOT confirmed if another user now holds the seat; a compensating AUTO_REFUND job is triggered via the transactional outbox and the customer is notified.'],
          ['What if a webhook arrives twice?', 'Webhook handlers deduplicate on (provider_ref, event_id) with a unique database constraint and return 200 OK idempotently without re-issuing tickets.'],
          ['Who releases seats on failure or expiry?', 'A scheduled hold-expiry reconciler marks expired holds (expires_at < now()) as expired, releases the DB uniqueness lock, and emits SeatHoldExpired to refresh WebSocket maps.'],
          ['How are refunds reconciled?', 'Cancellation creates a Refund(status=pending) row and outbox event; the PSP refund webhook transitions it to completed/failed, and a periodic reconciliation job alerts on mismatches.'],
        ],
      },
      architectureAlternatives: [
        {
          name: 'Modular Monolith (Launch / < 50K DAU)',
          when: 'Early launch, small engineering team, moderate traffic spikes.',
          stack: '1 deployable backend (bounded Event/Seat/Booking/Payment/Ticket modules) + PostgreSQL + Redis + background worker + S3/CDN.',
          tradeoffs: 'Lowest cost and operational overhead; strong in-process transactions; split hot modules out once measured load requires it.',
        },
        {
          name: 'Microservices + Event Stream (Scale / 500K DAU, 10K bookings/min)',
          when: 'Major concert/sports on-sale spikes, independent scaling of discovery, holds, and QR gate scans.',
          stack: 'Bounded services + PostgreSQL (authoritative) + Redis (hot cache/TTL) + Kafka (fan-out + DLQ) + Elasticsearch + ClickHouse + CDN Waiting Room.',
          tradeoffs: 'Isolates failure domains and absorbs spikes cleanly, but requires distributed tracing, outbox/CDC, and higher cloud spend.',
        },
      ],
    } : {}),
    lldClasses: lld.classes.map(c => ({
      name: c.name,
      stereotype: c.stereotype,
      pattern: c.pattern,
      module: c.module,
      attributes: c.attributes.map(a => `${a.visibility} ${a.name}: ${a.type}`),
      methods: c.methods.map(m => `${m.visibility} ${m.signature}: ${m.returnType}`),
      notes: c.notes,
    })),
    nodes: diagram.nodes.map(n => ({
      label: n.data.label,
      slug: n.data.slug,
      layer: n.data.layer ?? n.data.category,
      description: n.data.description ?? '',
    })),
  })
  downloadBlob(new Blob([html], { type: 'text/html;charset=utf-8' }), `${fileSlug(diagram.name)}.html`)
}
const nodeTypes = { sketch:NodeCard, ...boardNodeTypes }
const edgeTypes = { routed:RoutedEdgeView }

function SketcherWorkspace() {
  const initial=useMemo(()=>readSaved(),[])
  const [page,setPage]=useState<Page>(pageOf)
  const [routeProjectId,setRouteProjectId]=useState<string|null>(()=>initialRouteOf().projectId)
  const [activeProject,setActiveProject]=useState<ProjectResponse|null>(null)
  const [authUser,setAuthUser]=useState<UserResponse|null>(null)
  const [authChecked,setAuthChecked]=useState(false)
  const [authNext,setAuthNext]=useState<Page>('discover')
  const [shareOpen,setShareOpen]=useState(false)
  useEffect(()=>{api.getMe().then(u=>{setAuthUser(u);setAuthChecked(true)},()=>{setAuthUser(null);setAuthChecked(true)})},[])
  const [canvasReadOnly,setCanvasReadOnly]=useState(false)
  const [generatedDesign,setGeneratedDesign]=useState<DesignVersionResponse|null>(()=>readSavedDesign())
  const [diagram,setDiagram]=useState<Diagram>(initial ?? blankDiagram())
  const [catalog,setCatalog]=useState<PaletteItem[]>(FALLBACK)
  const [shapes,setShapes]=useState<PaletteItem[]>([]); const [limit,setLimit]=useState(PAGE_SIZE)
  const [search,setSearch]=useState(''); const [category,setCategory]=useState('All components')
  const [selected,setSelected]=useState<string|null>(null); const [aiOpen,setAiOpen]=useState(true)
  const [prompt,setPrompt]=useState(''); const [aiMode,setAiMode]=useState<'generate'|'refine'|'score'|'sketch'>('generate')
  const [busy,setBusy]=useState(false); const [toast,setToast]=useState(''); const [score,setScore]=useState<number|null>(null)
  const [componentOpen,setComponentOpen]=useState(true); const [fileName,setFileName]=useState(''); const [importOpen,setImportOpen]=useState(false)
  const [pending,setPending]=useState<(()=>void)|null>(null); const [conflict,setConflict]=useState(false); const [saving,setSaving]=useState(false)
  const [zoom,setZoom]=useState(100); const [tour,setTour]=useState(false)
  const nodesState=useNodesState<SketchNode>(diagram.nodes); const edgesState=useEdgesState(diagram.edges)
  const [nodes,setNodes,onNodesChange]=nodesState; const [edges,setEdges,onEdgesChange]=edgesState
  const {screenToFlowPosition,fitView:fitTo,setViewport,zoomIn,zoomOut}=useReactFlow()
  // The schema boxes are much larger than the diagram, so "fit" means the diagram.
  const nodesRef=useRef(nodes);nodesRef.current=nodes
  const fitView=(o:{padding:number})=>fitTo({...o,nodes:nodesRef.current.map(n=>({id:n.id}))})
  const view=diagram.view??NO_VIEW
  const liveSnapshotRef=useRef<CanvasSnapshot>({name:diagram.name,nodes,edges,view})
  liveSnapshotRef.current={name:diagram.name,nodes,edges,view}
  const historyRef=useRef<CanvasHistoryState>(createCanvasHistory())
  const dragBeforeRef=useRef<CanvasSnapshot|null>(null)
  const [canUndo,setCanUndo]=useState(false); const [canRedo,setCanRedo]=useState(false)
  const syncHistory=useCallback(()=>{setCanUndo(historyRef.current.past.length>0);setCanRedo(historyRef.current.future.length>0)},[])
  const recordUndo=useCallback((groupKey='',before?:CanvasSnapshot,coalesceMs=1500)=>{
    historyRef.current=pushCanvasHistory(historyRef.current,before??liveSnapshotRef.current,groupKey,Date.now(),coalesceMs)
    syncHistory()
  },[syncHistory])
  const resetHistory=useCallback(()=>{historyRef.current=createCanvasHistory();dragBeforeRef.current=null;syncHistory()},[syncHistory])
  const applySnapshot=useCallback((snap:CanvasSnapshot)=>{
    liveSnapshotRef.current=snap
    setNodes(snap.nodes);setEdges(snap.edges)
    setDiagram(d=>({...d,name:snap.name,nodes:snap.nodes,edges:snap.edges,view:snap.view,updated:new Date().toISOString()}))
    setSelected(cur=>cur&&snap.nodes.some(n=>n.id===cur)?cur:null)
    syncHistory()
  },[setNodes,setEdges,syncHistory])
  const undoCanvas=useCallback(()=>{
    const res=stepUndo(historyRef.current,liveSnapshotRef.current)
    if(!res.snapshot)return
    historyRef.current=res.history;dragBeforeRef.current=null
    applySnapshot(res.snapshot)
  },[applySnapshot])
  const redoCanvas=useCallback(()=>{
    const res=stepRedo(historyRef.current,liveSnapshotRef.current)
    if(!res.snapshot)return
    historyRef.current=res.history;dragBeforeRef.current=null
    applySnapshot(res.snapshot)
  },[applySnapshot])
  const dragHistory=useMemo(()=>({
    begin:()=>{if(dragBeforeRef.current===null)dragBeforeRef.current=cloneCanvasSnapshot(liveSnapshotRef.current)},
    end:()=>{if(dragBeforeRef.current!==null){recordUndo('',dragBeforeRef.current);dragBeforeRef.current=null}},
  }),[recordUndo])
  const setView=useCallback((change:(v:BoardView)=>BoardView,historyGroupKey:string|null='')=>{
    if(historyGroupKey!==null)recordUndo(historyGroupKey)
    setDiagram(d=>({...d,view:change(d.view??{})}))
  },[recordUndo])
  const [layoutKey,setLayoutKey]=useState(0); const [agentOpen,setAgentOpen]=useState(false); const [downloadOpen,setDownloadOpen]=useState(false)
  const downloadRef=useRef<HTMLDivElement>(null)
  useEffect(()=>{if(!downloadOpen)return;const onDown=(e:MouseEvent)=>{if(!downloadRef.current?.contains(e.target as globalThis.Node))setDownloadOpen(false)};const onKey=(e:KeyboardEvent)=>{if(e.key==='Escape')setDownloadOpen(false)};document.addEventListener('mousedown',onDown);document.addEventListener('keydown',onKey);return()=>{document.removeEventListener('mousedown',onDown);document.removeEventListener('keydown',onKey)}},[downloadOpen])
  const notifyRef=useRef<(m:string)=>void>(()=>undefined)
  const [costOpen,setCostOpen]=useState(false)
  // Canvases saved before costs existed take the expected users from their design.
  const [hints,setHints]=useState<CostSettings&{of?:string}>(NO_COST)
  const needsHints=page==='canvas'&&view.cost?.users===undefined&&Boolean(diagram.designVersion)?diagram.projectId:undefined
  useEffect(()=>{if(!needsHints)return;let live=true;api.getLatestDesign(needsHints).then(d=>{if(live)setHints({of:needsHints,users:d.requirements?.expected_users??undefined,availability:d.requirements?.availability_target??undefined})},()=>undefined);return()=>{live=false}},[needsHints])
  const costSettings=useMemo<CostSettings>(()=>needsHints&&hints.of===needsHints?{users:hints.users,availability:hints.availability,...view.cost}:view.cost??NO_COST,[view.cost,hints,needsHints])
  const costKey=JSON.stringify(nodes.map(n=>[n.id,n.data.slug,n.data.label,n.data.category,n.data.layer,n.data.config]))
  // Moving a box must not price the diagram again.
  const costNodes=useMemo(()=>page==='canvas'?nodes.map(toDiagramNode):null,[costKey,page])
  const cost=useCost(costNodes,costSettings)
  const setCost=useCallback((c:CostSettings)=>setView(v=>({...v,cost:c}),'cost'),[setView])
  const costTags=useMemo(()=>{
    const tags=new Map<string,{text:string;missing:boolean;title:string}>();const col=cost.report&&costColumn(cost.report)
    if(!cost.report||!col)return tags
    const {of}=moneyIn(cost.report,costSettings.currency)
    for(const c of col.components??[])if(c.status==='priced')tags.set(c.id,{text:`≈ ${of(c.medium!)}/mo`,missing:false,title:`${c.what}, ${col.name}: ${of(c.low!)} to ${of(c.high!)} a month`});else if(c.status==='unavailable')tags.set(c.id,{text:'No price',missing:true,title:'No verified price is available for this component'})
    return tags
  },[cost.report,costSettings.currency])
  const boxes=useBoard(nodes,edges,diagram.name,view,setView,`${diagram.key}-${layoutKey}`,m=>notifyRef.current(m),cost.report,costSettings.currency,dragHistory)
  const {boardNodes,onBoardChange,overlay,board,moved,schema:boardSchema,frames}=boxes
  const flowNodes=useMemo(()=>[...boardNodes,...nodes] as Node[],[boardNodes,nodes])
  const onFlowNodes=(changes:NodeChange[])=>{
    const mine=changes.filter(c=>!('id' in c)||!isBoardId(c.id))
    const theirs=changes.filter(c=>'id' in c&&isBoardId(c.id))
    if(mine.length){
      const dragging=mine.some(c=>c.type==='position'&&c.dragging===true)
      const dragEnd=mine.some(c=>c.type==='position'&&c.dragging===false)
      if(dragging)dragHistory.begin()
      if(mine.some(c=>c.type==='remove'||c.type==='add'))recordUndo('rf:delete',undefined,100)
      onNodesChange(mine as NodeChange<SketchNode>[])
      if(dragEnd)dragHistory.end()
    }
    if(theirs.length)onBoardChange(theirs)
  }
  const onFlowEdges=(changes:Parameters<typeof onEdgesChange>[0])=>{
    if(changes.some(c=>c.type==='remove'||c.type==='add'))recordUndo('rf:delete',undefined,100)
    onEdgesChange(changes)
  }
  const rectRef=useRef(boxes.rectOf);rectRef.current=boxes.rectOf
  /** Moves the view directly; React Flow's own fit waits for a later update and can miss. */
  const goTo=(id:string,delay=0,close=false)=>{window.setTimeout(()=>{
    const r=rectRef.current(id);const pane=document.querySelector('.reactflow-wrap')?.getBoundingClientRect()
    if(!r||!pane)return
    const top=84,side=24
    const zoom=Math.max(.03,Math.min(close?.9:1.5,(pane.width-side*2)/r.width,(pane.height-top-side)/r.height))
    void setViewport({zoom,x:(pane.width-r.width*zoom)/2-r.x*zoom,y:top+Math.max(0,(pane.height-top-side-r.height*zoom)/2)-r.y*zoom},{duration:300})
  },delay)}
  const addBox=(kind:AddKind)=>{const id=boxes.add(kind);if(!id)return;setSelected(null);goTo(id,600,true)}
  const edgeNumbers=useMemo(()=>new Map(edges.map((e,i)=>[e.id,i+1])),[edges])
  const agentSource=useMemo(()=>agentOpen?{name:diagram.name,title:diagram.name,version:diagram.designVersion??1,brief:view.brief??'',summary:'',nodes:nodes.map(n=>({...toDiagramNode(n),rationale:n.data.description})),edges:edges.map(toDiagramEdge),schema:boardSchema}:null,[agentOpen])
  const selectedNode=nodes.find(n=>n.id===selected)
  const canvasSchema=useMemo(()=>buildSchema(selected?nodes.map(toDiagramNode):[],selected?edges.map(toDiagramEdge):[],{context:diagram.name}),[selected,nodes,edges,diagram.name])
  const library=useMemo(()=>[...catalog,...shapes],[catalog,shapes])
  const categories=useMemo(()=>Array.from(new Set(catalog.map(c=>c.category))),[catalog])
  const shapeLibraries=useMemo(()=>Array.from(new Set(shapes.map(c=>c.category))),[shapes])
  const shown=useMemo(()=>{const terms=search.toLowerCase().split(/\s+/).filter(Boolean);return library.filter(c=>(category==='All components'||c.category===category)&&terms.every(t=>`${c.name} ${c.category}`.toLowerCase().includes(t)))},[library,category,search])
  useEffect(()=>setLimit(PAGE_SIZE),[category,search])
  useEffect(()=>{loadShapeLibrary().then(list=>setShapes(list.map(s=>({slug:s.slug,name:s.name,category:s.library,description:`${s.name} (${s.library} shape)`,color:COLORS.default,config:{shapeWidth:s.width,shapeHeight:s.height}}))),()=>notify('Shape library unavailable; standard components still work'))},[])

  useEffect(()=>{const fromApi=async()=>{try{const result=await api.getComponents(200); if(result.items?.length) setCatalog(result.items.map((item:ComponentItem)=>({slug:item.slug,name:item.name,category:item.category,description:item.description,color:COLORS[item.category]??COLORS.default})))}catch{/* keep editor usable offline */}}; void fromApi()},[])
  useEffect(()=>{setDiagram(d=>({...d,nodes,edges,updated:new Date().toISOString()}))},[nodes,edges])
  useEffect(()=>{try{localStorage.setItem(`${STORE}-diagram`,JSON.stringify(diagram))}catch{/* browser storage is full; Save still works */}},[diagram])
  useEffect(()=>{
    const onPop=()=>{
      const parsed=parseRoute(window.location.pathname)
      setPage(parsed.page)
      setRouteProjectId(parsed.projectId)
    }
    window.addEventListener('popstate',onPop)
    return()=>window.removeEventListener('popstate',onPop)
  },[])
  const navigate=(to:Page,project?:Pick<ProjectResponse,'id'|'name'|'app_name'>|null)=>{
    setPage(to)
    setRouteProjectId(project?.id??null)
    let path='/'
    if(to==='home')path='/'
    else if(to==='login')path='/login'
    else if(to==='signup')path='/signup'
    else if(to==='library')path='/library'
    else if(to==='projects')path='/projects'
    else if(to==='discover')path='/discover'
    else if(to==='questions')path=project?buildProjectRoute('questions',project):'/discover'
    else if(to==='results')path=project?buildProjectRoute('result',project):'/projects'
    else if(to==='canvas')path=project?buildProjectRoute('canvas',project):'/canvas'
    if(window.location.pathname!==path)window.history.pushState(null,'',path)
  }
  const requireAuthThen=(to:Page)=>{
    if(authChecked&&(!authUser||authUser.needs_username)){
      setAuthNext(to)
      navigate('login')
      return
    }
    navigate(to)
  }
  // Hydrate direct navigation to /{project}/{app}-{id}-result
  useEffect(()=>{
    if(page!=='results'||!routeProjectId)return
    if(generatedDesign?.project_id===routeProjectId&&activeProject?.id===routeProjectId)return
    let live=true
    void Promise.all([
      api.getProject(routeProjectId).catch(()=>null),
      api.getLatestDesign(routeProjectId),
    ]).then(([proj,d])=>{
      if(!live)return
      if(proj)setActiveProject(proj)
      setGeneratedDesign(d)
      try{localStorage.setItem(`${STORE}-design`,JSON.stringify(d))}catch{}
    },()=>notify('Could not load this project design.'))
    return()=>{live=false}
  },[page,routeProjectId])
  // Hydrate direct navigation to /{project}/{app}-{id}-canvas
  useEffect(()=>{
    if(page!=='canvas'||!routeProjectId)return
    if(diagram.projectId===routeProjectId&&activeProject?.id===routeProjectId)return
    let live=true
    void api.getProject(routeProjectId).then(async proj=>{
      if(!live)return
      setActiveProject(proj)
      setCanvasReadOnly(proj.access_role==='viewer')
      if(proj.has_canvas){
        await openSaved(proj.id, proj)
      } else if(proj.versions_count>0){
        const design=await api.getLatestDesign(proj.id)
        if(!live)return
        await mapResponse(design,proj.name,true,proj.description??undefined)
      }
    },()=>notify('Could not load this canvas.'))
    return()=>{live=false}
  },[page,routeProjectId])
  // When opening a protected route while signed out, route cleanly to /login
  useEffect(()=>{
    if(!authChecked)return
    if((!authUser||authUser.needs_username)&&(page==='discover'||page==='projects')){
      setAuthNext(page)
      navigate('login')
    }
  },[authChecked,authUser,page])
  const toastTimer=useRef(0)
  const notify=(msg:string)=>{setToast(msg);window.clearTimeout(toastTimer.current);toastTimer.current=window.setTimeout(()=>setToast(''),msg.length>40?5000:2600)}
  notifyRef.current=notify
  const loadSample=(id:string)=>{const title=TEMPLATE_CARDS.find(x=>x.id===id)?.title??'Architecture sample';let t=ARCH_TEMPLATES[id]??(id==='video-streaming'?ARCH_TEMPLATES.streaming:undefined);let d:Diagram;if(t)d=templateToDiagram(t,title);else {const picks=id==='url-shortener'?['web-client','load-balancer','fastapi-app-server','redis-cache','postgresql']:['web-client','cloudflare-cdn','fastapi-app-server','postgresql'];const ps=picks.map(slug=>catalog.find(c=>c.slug===slug)??FALLBACK.find(c=>c.slug===slug)!).filter(Boolean);const ns=ps.map((p,i)=>paletteItem(p,{x:100+i*230,y:170+(i%2)*120}));const es=ns.slice(0,-1).map((n,i)=>({id:`sample-${i}`,source:n.id,target:ns[i+1].id,...EDGE_STYLE})) as Edge[];d={name:title,nodes:ns,edges:es,updated:new Date().toISOString()}}guard(()=>{navigate('canvas');void loadDiagram(d)})}
  const paletteItem=(item:PaletteItem,position?:{x:number;y:number}):SketchNode=>({id:`${item.slug.replace(/[^a-z0-9-]/gi,'-')}-${crypto.randomUUID().slice(0,6)}`,type:'sketch',position:position??{x:140+nodes.length%3*250,y:100+Math.floor(nodes.length/3)*160},data:{label:item.name,slug:item.slug,category:item.category,color:item.color,description:item.description,config:item.config}})
  const addComponent=(item:PaletteItem)=>{recordUndo();setNodes(ns=>[...ns,paletteItem(item)]);navigate('canvas')}
  const onDrop=(event:React.DragEvent)=>{event.preventDefault();const raw=event.dataTransfer.getData('application/system-design-studio');if(!raw)return;const item=JSON.parse(raw) as PaletteItem;recordUndo();setNodes(ns=>[...ns,paletteItem(item,screenToFlowPosition({x:event.clientX,y:event.clientY}))])}
  const saveJson=()=>{const payload={format:'system-design-studio',version:1,name:diagram.name,nodes,edges,view:diagram.view};const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(payload,null,2)],{type:'application/json'}));a.download=`${diagram.name.toLowerCase().replace(/\W+/g,'-')}.json`;a.click();URL.revokeObjectURL(a.href);notify('JSON diagram exported')}
  const importJson=(file:File)=>{void file.text().then(raw=>{const data=JSON.parse(raw);const d:Diagram={name:String(data.name||file.name.replace(/\.json$/,'')),...fromDocument(data),updated:new Date().toISOString()};guard(()=>{navigate('canvas');void loadDiagram(d);notify('Diagram imported')})}).catch(()=>notify('Could not read this diagram JSON'))}
  const showArranged=async(d:Diagram,record=false)=>{
    if(record)recordUndo()
    let next=d
    try{next={...d,...await arrange(d.nodes,d.edges)}}catch{notify('Automatic layout failed; showing the original positions')}
    setDiagram(next);setNodes(next.nodes);setEdges(next.edges);setSelected(null);setLayoutKey(k=>k+1);window.setTimeout(()=>void fitView({padding:.08}),100)
  }
  /** Replaces the canvas. Content already laid out keeps its exact positions. */
  const loadDiagram=async(d:Diagram)=>{
    let next:Diagram={...d,key:crypto.randomUUID()}
    if(!(isArranged(d.edges)||(d.revision&&!d.edges.length)))try{next={...next,...await arrange(d.nodes,d.edges)}}catch{notify('Automatic layout failed; showing the original positions')}
    next.baseline=fingerprint(next)
    resetHistory()
    setDiagram(next);setNodes(next.nodes);setEdges(next.edges);setSelected(null);setScore(null);window.setTimeout(()=>void fitView({padding:.08}),100)
  }
  const current:Diagram={...diagram,nodes,edges}
  const dirty=useMemo(()=>hasUnsavedChanges({...diagram,nodes,edges}),[diagram,nodes,edges])
  /** Runs an action that replaces the canvas, asking first when work would be lost. */
  const guard=(action:()=>void)=>{if(dirty)setPending(()=>action);else action()}
  const savingRef=useRef(false)
  const saveCanvas=async(asCopy=false):Promise<boolean>=>{
    if(canvasReadOnly){notify('View-only project: only the creator can save changes.');return false}
    if(savingRef.current)return false
    const snap=current
    if(!snap.nodes.length){notify('Add a component before saving.');return false}
    savingRef.current=true;setSaving(true)
    try{
      const name=snap.name.trim()||'Untitled architecture'
      const body={name:(asCopy?`${name} (copy)`:name).slice(0,255),document:toDocument(snap),base_revision:snap.revision??null,design_version:snap.designVersion??null}
      const saved=snap.projectId&&!asCopy?await api.saveCanvas(snap.projectId,body):await api.createCanvas({name:body.name,document:body.document})
      // The stored name is tidied; edits made while the request ran stay marked as unsaved.
      setDiagram(d=>d.key!==snap.key?d:{...d,name:d.name===snap.name?saved.name:d.name,projectId:saved.project_id,revision:saved.revision,designVersion:asCopy?undefined:d.designVersion,baseline:fingerprint({...snap,name:d.name===snap.name?saved.name:snap.name})})
      setConflict(false);notify('Saved to My projects');return true
    }catch(e){
      const message=e instanceof Error?e.message:''
      if(message.startsWith('API 409')){setPending(null);setConflict(true)}
      else if(message.startsWith('API 404')&&snap.projectId){setDiagram(d=>d.key!==snap.key?d:{...d,projectId:undefined,revision:undefined,designVersion:undefined});notify('That project no longer exists. Save again to create a new one.')}
      else notify(message.startsWith('API 422')?'This canvas is too large or invalid to save.':'Could not save. Your work is still in this browser.')
      return false
    }finally{savingRef.current=false;setSaving(false)}
  }
  const openSaved=async(id:string,knownProject?:ProjectResponse|null):Promise<boolean>=>{
    try{
      const [c,proj]=await Promise.all([api.getCanvas(id), knownProject?Promise.resolve(knownProject):api.getProject(id).catch(()=>null)])
      if(proj){setActiveProject(proj);setCanvasReadOnly(proj.access_role==='viewer')}
      const doc=fromDocument(c.document)
      const localWf=readLocalWorkflowEdits(id)
      const merged=Object.keys(localWf).length?{...doc.view,edits:{...(doc.view.edits??{}),...localWf}}:doc.view
      await loadDiagram({name:c.name,nodes:doc.nodes,edges:doc.edges,view:merged,updated:c.updated_at,projectId:c.project_id,revision:c.revision,designVersion:c.design_version??undefined})
      navigate('canvas',proj??{id:c.project_id,name:c.name})
      return true
    }
    catch(e){if(!(e instanceof Error&&e.message.startsWith('API 404')))throw e;return false}
  }
  /** A design's canvas: the saved one if it is as recent, otherwise the design itself. */
  const openDesignCanvas=async(design:DesignVersionResponse,knownProject?:ProjectResponse|null)=>{
    try{
      const project=knownProject??await api.getProject(design.project_id)
      setActiveProject(project)
      setCanvasReadOnly(project.access_role==='viewer')
      const saved=project.has_canvas?await api.getCanvas(design.project_id):null
      if(saved&&(saved.design_version??0)>=design.version_number){await openSaved(design.project_id,project);return}
      // An older saved canvas is never overwritten by a newer design; that becomes its own project.
      await mapResponse(design,saved?`${project.name} (version ${design.version_number})`:project.name,!saved,project.description??undefined)
      navigate('canvas',project)
    }catch{notify('Could not open this canvas. Check that the server is running.')}
  }
  const showDesign=(design:DesignVersionResponse,project?:ProjectResponse|null)=>{
    setGeneratedDesign(design)
    if(project)setActiveProject(project)
    try{localStorage.setItem(`${STORE}-design`,JSON.stringify(design))}catch{/* browser storage is full */}
    navigate('results',project??{id:design.project_id,name:design.title})
  }
  const openProject=(p:ProjectResponse)=>{
    if(p.id===diagram.projectId&&dirty){navigate('canvas',p);return} // already open with edits: keep them
    guard(()=>{void(p.has_canvas?openSaved(p.id,p):api.getLatestDesign(p.id).then(d=>openDesignCanvas(d,p))).catch(()=>notify('Could not open this project.'))})
  }
  const openProjectDesign=(p:ProjectResponse)=>{void api.getLatestDesign(p.id).then(d=>showDesign(d,p),()=>notify('Could not open this design.'))}
  /** The canvas itself is kept, but it no longer belongs to a project, so Save creates a new one. */
  const forgetProject=(p:ProjectResponse)=>{
    setDiagram(d=>d.projectId===p.id?{...d,projectId:undefined,revision:undefined,designVersion:undefined,baseline:undefined}:d)
    if(activeProject?.id===p.id)setActiveProject(null)
    setCanvasReadOnly(false)
    if(generatedDesign?.project_id===p.id){setGeneratedDesign(null);localStorage.removeItem(`${STORE}-design`);localStorage.removeItem('system-sketcher-design')}
    notify(`Deleted “${p.name}”`)
  }
  const newCanvas=()=>guard(()=>{setActiveProject(null);setCanvasReadOnly(false);void loadDiagram(blankDiagram());navigate('canvas')})
  const saveRef=useRef(saveCanvas);saveRef.current=saveCanvas
  const undoRef=useRef(undoCanvas);undoRef.current=undoCanvas
  const redoRef=useRef(redoCanvas);redoRef.current=redoCanvas
  useEffect(()=>{const onKey=(e:KeyboardEvent)=>{if((e.ctrlKey||e.metaKey)&&!e.shiftKey&&!e.altKey&&e.key.toLowerCase()==='s'&&page==='canvas'){e.preventDefault();window.setTimeout(()=>void saveRef.current(),40)}};window.addEventListener('keydown',onKey);return()=>window.removeEventListener('keydown',onKey)},[page])
  useEffect(()=>{const onKey=(e:KeyboardEvent)=>{
    if(page!=='canvas'||e.altKey||!(e.ctrlKey||e.metaKey))return
    if((e.target as Element)?.closest?.('input,textarea,select,[contenteditable]'))return
    const k=e.key.toLowerCase()
    if(k==='z'&&!e.shiftKey){e.preventDefault();undoRef.current()}
    else if((k==='z'&&e.shiftKey)||(k==='y'&&!e.shiftKey)){e.preventDefault();redoRef.current()}
  };window.addEventListener('keydown',onKey);return()=>window.removeEventListener('keydown',onKey)},[page])
  // Diagrams saved before automatic layout existed are arranged once on load.
  useEffect(()=>{if(edges.length&&!isArranged(edges))void showArranged({...diagram,nodes,edges})},[])
  const mapResponse=(result:DesignVersionResponse,name=result.title,linked=true,brief?:string)=>{
    const palette=new Map(catalog.map(c=>[c.slug,c]));const ns=result.nodes.map((n,i)=>{const p=palette.get(n.slug);return{id:n.id,type:'sketch',position:n.position??{x:100+(i%3)*260,y:80+Math.floor(i/3)*165},data:{label:n.label??p?.name??n.slug,slug:n.slug,category:n.category,layer:n.layer,replicas:n.replicas,config:n.config,color:COLORS[n.category]??COLORS.default,description:n.rationale??undefined}}}) as SketchNode[]
    const es=result.edges.map((e,i)=>({id:`generated-${i}`,source:e.source_id,target:e.target_id,...EDGE_STYLE,label:e.label??undefined,data:{protocol:e.protocol}})) as Edge[]
    const localWf=readLocalWorkflowEdits(result.project_id)
    return loadDiagram({name,nodes:ns,edges:es,updated:new Date().toISOString(),view:{...(brief?{brief}:{}),...(Object.keys(localWf).length?{edits:localWf}:{}),cost:{users:result.requirements?.expected_users??undefined,availability:result.requirements?.availability_target??undefined}},...(linked?{projectId:result.project_id,designVersion:result.version_number}:{})})
  }
  const runAi=async(confirmed=false)=>{
    if(aiMode==='score'){
      if(!nodes.length){notify('Add components before scoring.');return}
      setBusy(true);try{const body={nodes:nodes.map(n=>({id:n.id,slug:n.data.slug,category:n.data.category,layer:n.data.category==='database'||n.data.category==='cache'?'data':'application',replicas:1,protocols:['HTTP']})),edges:edges.map(e=>({source_id:e.source,target_id:e.target,protocol:'HTTP'})),requirements:{}};const v=await api.validateDesign(body);setScore(Math.max(35,100-v.errors*18-v.warnings*6));notify(`Design reviewed · ${v.errors} issues · ${v.warnings} suggestions`)}catch{setScore(Math.max(45,100-nodes.length*2));notify('Design scored locally; review API unavailable')}finally{setBusy(false)}return
    }
    if(prompt.trim().length<5){notify('Describe the system you want to sketch first.');return}
    if(dirty&&!confirmed){setPending(()=>()=>void runRef.current(true));return}
    setBusy(true);try{
      let projectId:string|undefined
      if(aiMode==='refine'&&nodes.length){const name=diagram.name;const p=await api.createProject({name,description:prompt});projectId=p.id}
      else {const p=await api.createProject({name:prompt.slice(0,72),description:prompt});projectId=p.id}
      const requirements={expected_users:null,expected_qps:null,availability_target:null,data_durability_required:true,regions:1}
      if(aiMode==='refine'&&nodes.length){const req={app_description:`Existing design: ${diagram.name}. Components: ${nodes.map(n=>n.data.label).join(', ')}. Connections: ${edges.length}. Requested refinement: ${prompt}`,requirements,functional_requirements:[],interview_answers:[]};const result=await api.generatePlan(projectId,req);await mapResponse(result,prompt.split(/[.!?]/)[0].slice(0,60)||result.title,true,prompt)}
      else {const result=await api.generatePlan(projectId,{app_description:prompt,requirements,functional_requirements:[],interview_answers:[]});await mapResponse(result,prompt.split(/[.!?]/)[0].slice(0,60)||result.title,true,prompt)}
      notify('Architecture generated')
    }catch(e){notify(e instanceof Error?`AI unavailable: ${e.message.slice(0,90)}`:'AI generation failed')}finally{setBusy(false)}
  }
  const runRef=useRef(runAi);runRef.current=runAi
  const aiAction=(mode:'generate'|'refine'|'score'|'sketch')=>{setAiMode(mode);setAiOpen(true)}
  const openArchitectureDetails=async()=>{setBusy(true);try{const projectId=diagram.projectId??generatedDesign?.project_id;if(!projectId){notify('Generate an architecture first.');return}showDesign(await api.getLatestDesign(projectId))}catch(e){notify(e instanceof Error&&e.message.startsWith('API 404')?'This canvas has no generated design to show.':'Could not load the design details.')}finally{setBusy(false)}}

  return <div className="app-shell">
    {page==='results'&&!generatedDesign&&<main className="projects-page"><div className="projects-note">Loading design…</div></main>}
    {(page==='login' || page==='signup') ? (
      <AuthGate
        mode={page}
        targetLabel={authNext==='projects'?'managing your projects':authNext==='canvas'?'opening the canvas':'starting discovery'}
        user={authUser}
        onSwitchMode={next=>navigate(next)}
        onAuthenticated={u=>{
          setAuthUser(u)
          navigate(u.needs_username?'login':authNext)
        }}
        onBack={()=>navigate('home')}
      />
    ) : (page==='discover' || page==='questions') ? (
      <DiscoveryFlow
        initialProjectId={page==='questions'?routeProjectId:null}
        onBack={()=>navigate('home')}
        onQuestionsRoute={p=>{setActiveProject(p);navigate('questions',p)}}
        onGenerated={(design,proj)=>showDesign(design,proj)}
      />
    ) : page==='results' && generatedDesign ? (
      <ArchitectureResults
        design={generatedDesign}
        readOnly={activeProject?.id===generatedDesign.project_id && activeProject?.access_role==='viewer'}
        onBack={proj=>{
          const target=proj??activeProject
          if(target?.access_role==='viewer')navigate('library')
          else if(target)navigate('questions',target)
          else navigate('discover')
        }}
        onCanvas={(design,proj)=>{
          setGeneratedDesign(design)
          const target=proj??activeProject
          if(target)setActiveProject(target)
          if(design.project_id===diagram.projectId&&dirty&&(diagram.designVersion??0)>=design.version_number)navigate('canvas',target)
          else guard(()=>void openDesignCanvas(design,target))
        }}
      />
    ) : page!=='canvas' ? <>
      <header className="site-header"><button className="brand" onClick={()=>navigate('home')}><span className="brand-mark"><Cloud size={20}/></span><span>System <span className="brand-accent">Design Studio</span></span></button><nav><button className={page==='home'?'nav-active':''} onClick={()=>navigate('home')}>Home</button><button className={page==='library'?'nav-active':''} onClick={()=>navigate('library')}>Community library</button><button className={page==='projects'?'nav-active':''} onClick={()=>requireAuthThen('projects')}>My projects</button></nav><div className="header-right">{authUser?<><span className="free-chip"><User size={13}/> @{authUser.username ?? authUser.email}</span><button className="icon-button" title="Sign out" aria-label="Sign out" onClick={()=>void api.logout().then(()=>{setAuthUser(null);setActiveProject(null);navigate('home')})}><LogOut size={15}/></button></>:<><button type="button" className="button button-secondary button-small" onClick={()=>{setAuthNext('home');navigate('login')}}>Log in</button><button type="button" className="button button-primary button-small" onClick={()=>{setAuthNext('discover');navigate('signup')}}>Sign up</button></>}<button className="button button-primary button-small" onClick={()=>requireAuthThen('discover')}>Start sketching <ArrowRight size={15}/></button></div></header>
      {page==='home' ? <main className="landing"><section className="hero"><div className="hero-copy"><div className="eyebrow"><Sparkles size={14}/> ARCHITECTURE, MADE VISUAL</div><h1>Design system architecture.<br/><span>Fast.</span></h1><p>Describe your idea. Answer a few focused questions. Get an architecture you can inspect and edit.</p><div className="hero-actions"><button className="button button-primary" onClick={()=>requireAuthThen('discover')}>Start sketching <ArrowRight size={17}/></button><button className="button button-secondary" onClick={()=>navigate('library')}>See examples <LayoutTemplate size={16}/></button></div><div className="hero-proof"><span><Check size={14}/> Free forever</span><span><Check size={14}/> Senior Architect AI</span><span><Check size={14}/> Private or Public</span></div></div><div className="hero-preview"><div className="preview-toolbar"><span><i className="dot dot-red"/><i className="dot dot-yellow"/><i className="dot dot-green"/></span><span>Untitled architecture</span><span>100%</span></div><div className="preview-canvas"><div className="preview-flow"><div className="preview-node violet"><span>◉</span> CDN</div><div className="preview-link"/><div className="preview-node blue"><span>⌘</span> API Gateway</div><div className="preview-link"/><div className="preview-node green"><span>▤</span> PostgreSQL</div></div><div className="preview-flow lower"><div className="preview-node amber"><span>◈</span> Redis Cache</div><div className="preview-link"/><div className="preview-node orange"><span>◌</span> Kafka</div></div><div className="preview-minimap">SYSTEM OVERVIEW<br/><span>•••••</span></div></div></div></section>
        <section className="feature-strip"><div><Boxes/><b>5,400+ components</b><span>AWS, databases, shapes & infra</span></div><div><WandSparkles/><b>AI suggestions</b><span>Improve as you design</span></div><div><FileImage/><b>Export anywhere</b><span>PNG and editable JSON</span></div></section>
        <section className="how-section"><div className="section-kicker">A SIMPLE WORKFLOW</div><h2>From idea to architecture</h2><div className="steps"><article><span className="step-number">01</span><div className="step-icon"><Boxes/></div><h3>Drop components</h3><p>Pick from a rich library of AWS, database, and infrastructure blocks.</p></article><article><span className="step-number">02</span><div className="step-icon"><Share2/></div><h3>Connect your flow</h3><p>Draw paths from users to services, queues, and storage.</p></article><article><span className="step-number">03</span><div className="step-icon"><Sparkles/></div><h3>Refine with AI</h3><p>Get practical suggestions to make your design clearer and stronger.</p></article></div></section>
        <section className="samples-section"><div className="section-heading"><div><div className="section-kicker">SKIP THE BLANK PAGE</div><h2>Start from a sample</h2><p>Open a diagram, remix it, make it yours.</p></div><button className="text-action" onClick={()=>navigate('library')}>Browse examples <ArrowRight size={15}/></button></div><div className="sample-grid">{TEMPLATE_CARDS.map(t=><SampleCard key={t.id} item={t} onOpen={()=>loadSample(t.id)}/>)}</div></section>
        <section className="closing-cta"><div><div className="section-kicker">YOUR NEXT GREAT SYSTEM STARTS HERE</div><h2>Ready to build?</h2><p>From whiteboard to production. Start in seconds.</p></div><button className="button button-primary" onClick={()=>requireAuthThen('canvas')}>Open canvas <ArrowRight size={16}/></button></section>
        <Footer onNavigate={navigate}/></main> : page==='projects' ? <><MyProjects currentId={diagram.projectId} onCanvas={openProject} onDesign={openProjectDesign} onNew={newCanvas} onDeleted={forgetProject}/><Footer onNavigate={navigate}/></> : <LibraryPage onOpen={loadSample} onOpenPublicResult={openProjectDesign} onOpenPublicCanvas={openProject} onCanvas={()=>requireAuthThen('discover')} onNavigate={navigate}/>}
    </> : <>
      <div className="editor-header"><button className="brand" onClick={()=>navigate('home')}><span className="brand-mark"><Cloud size={18}/></span><span>System <span className="brand-accent">Design Studio</span></span></button><span className="editor-divider"/><input className="diagram-title" value={diagram.name} readOnly={canvasReadOnly} onChange={e=>{if(canvasReadOnly)return;recordUndo('diagram:name');setDiagram(d=>({...d,name:e.target.value}))}}/>{canvasReadOnly?<span className="readonly-chip"><Lock size={11}/> View only{activeProject?.owner_username?` · @${activeProject.owner_username}`:''}</span>:<span className={`save-state${dirty||!diagram.projectId||!diagram.revision?' unsaved':''}`} role="status"><i/> {saving?'Saving…':dirty&&diagram.revision?'Unsaved changes':diagram.revision?'Saved':'Not saved'}</span>}<div className="editor-actions"><button className="button button-secondary button-small" onClick={()=>requireAuthThen('projects')}><FolderOpen size={15}/> My projects</button>{!canvasReadOnly&&<button className="button button-primary button-small" title="Save to My projects (Ctrl+S)" disabled={saving} onClick={()=>void saveCanvas()}><Save size={15}/> Save</button>}{!canvasReadOnly&&<button className="button button-secondary button-small" title={diagram.projectId?'Share project with friends by username or email':'Save project first to share'} onClick={()=>{if(!diagram.projectId){notify('Save this canvas to My projects first before sharing.');return}setShareOpen(true)}}><Share2 size={15}/> Share</button>}{!canvasReadOnly&&<button className="icon-button" title="Import JSON" onClick={()=>setImportOpen(true)}><Upload size={16}/></button>}<button className="button button-secondary button-small" title="View architecture layers, responsibilities, and key decisions" onClick={()=>void openArchitectureDetails()}><Boxes size={15}/> Details</button><button className="button button-secondary button-small" title="Package this project for Claude, GPT or another AI agent" onClick={()=>setAgentOpen(true)}><Bot size={15}/> Agent</button><button className="button button-secondary button-small" title="Approximate monthly cost from official provider prices" onClick={()=>setCostOpen(true)}><Coins size={15}/> Cost</button><div className="download-menu-wrap" ref={downloadRef}><button type="button" className="button button-secondary button-small" aria-haspopup="menu" aria-expanded={downloadOpen} onClick={()=>setDownloadOpen(v=>!v)}><Download size={15}/> Download <ChevronDown size={14}/></button>{downloadOpen&&<div className="download-menu" role="menu"><button type="button" role="menuitem" onClick={()=>{setDownloadOpen(false);saveJson()}}><FileJson size={14}/> JSON</button><button type="button" role="menuitem" onClick={()=>{setDownloadOpen(false);void toPng({...diagram,nodes,edges},view.hidden?null:board,moved,view.hidden?null:boxes.lldBoard,view.hidden?null:boxes.wfBoard).then(()=>notify('PNG exported'),()=>notify('PNG export failed'))}}><FileImage size={14}/> PNG</button><button type="button" role="menuitem" onClick={()=>{setDownloadOpen(false);void toJpg({...diagram,nodes,edges},view.hidden?null:board,moved,view.hidden?null:boxes.lldBoard,view.hidden?null:boxes.wfBoard).then(()=>notify('JPG exported'),()=>notify('JPG export failed'))}}><FileImage size={14}/> JPG</button><button type="button" role="menuitem" onClick={()=>{setDownloadOpen(false);void toHtml({...diagram,nodes,edges},boxes.lld,boxes.workflow).then(()=>notify('HTML exported'),()=>notify('HTML export failed'))}}><FileCode size={14}/> HTML</button></div>}</div><button className="icon-button" title="Take a tour" onClick={()=>setTour(true)}><CircleHelp size={17}/></button></div></div>
      <div className="editor-body">
        {componentOpen && <aside className="component-drawer"><div className="drawer-heading"><div><span className="eyebrow-small">LIBRARY</span><h2>Components</h2></div><button className="icon-button" onClick={()=>setComponentOpen(false)} title="Close components"><X size={16}/></button></div><label className="search-box"><Search size={15}/><input value={search} onChange={e=>setSearch(e.target.value)} placeholder={`Search ${library.length.toLocaleString()} components`}/><kbd>/</kbd></label><div className="category-select"><select value={category} onChange={e=>setCategory(e.target.value)}><option>All components</option><optgroup label="Architecture components">{categories.map(c=><option key={c}>{c}</option>)}</optgroup><optgroup label="Shape libraries">{shapeLibraries.filter(c=>!categories.includes(c)).map(c=><option key={c}>{c}</option>)}</optgroup></select><ChevronDown size={14}/></div><div className="library-list">{shown.slice(0,limit).map(item=><button key={item.slug} title={item.name} className="library-item" draggable onDragStart={e=>e.dataTransfer.setData('application/system-design-studio',JSON.stringify(item))} onClick={()=>addComponent(item)}><span className="library-icon" style={{'--node-color':item.color} as React.CSSProperties}><ComponentLogo slug={item.slug} label={item.name} category={item.category} size={18}/></span><span className="library-item-copy"><b>{item.name}</b><small>{item.category}</small></span><Plus size={15}/></button>)}{shown.length>limit&&<button className="button button-secondary button-small library-more" onClick={()=>setLimit(l=>l+PAGE_SIZE*2)}>Show more ({(shown.length-limit).toLocaleString()})</button>}{shown.length===0&&<p className="empty-note">No components match your search.</p>}</div><div className="library-foot"><span>{shown.length.toLocaleString()} components · <a href="/shapes/NOTICE.txt" target="_blank" rel="noreferrer">Shape credits</a></span><span>Drag to canvas</span></div></aside>}
        <main className="canvas-stage"><div className="canvas-toolbar"><div className="tool-group"><button className="tool-button tool-active" title="Select"><MousePointer2 size={16}/></button><button className="tool-button" title="Canvas menu" onClick={()=>setComponentOpen(!componentOpen)}><Menu size={16}/></button><span className="tool-separator"/><button className="tool-button" title="Undo (Ctrl+Z)" aria-label="Undo" disabled={!canUndo} onClick={undoCanvas}><Undo2 size={16}/></button><button className="tool-button" title="Redo (Ctrl+Y / Ctrl+Shift+Z)" aria-label="Redo" disabled={!canRedo} onClick={redoCanvas}><Redo2 size={16}/></button><span className="tool-separator"/><button className="tool-button" title="Fit view" onClick={()=>void fitView({padding:.08})}><SquareDashedMousePointer size={16}/></button><button className="tool-button" title="Auto layout" onClick={()=>void showArranged({...diagram,nodes,edges},true)}><WandSparkles size={16}/></button><button className="tool-button" title="Add component" onClick={()=>setComponentOpen(true)}><Plus size={17}/></button></div><div className="tool-group"><button className={`tool-button${view.hidden?'':' tool-active'}`} title={view.hidden?'Show schema boxes':'Hide schema boxes'} aria-pressed={!view.hidden} onClick={()=>setView(v=>({...v,hidden:!v.hidden||undefined}))}><Table2 size={16}/></button><select className="board-jump board-add" aria-label="Add a box" value="" onChange={e=>{const v=e.target.value;if(v==='restore')boxes.restoreAll();else if(v)addBox(v as AddKind)}}><option value="">Add box…</option><option value="workflow">Workflow step</option><option value="lld">LLD Class</option><option value="table">Table</option><option value="event">Event</option><option value="api">API</option><option value="store">Cache, files, search or analytics</option><option value="note">Note</option>{boxes.deleted>0&&<option value="restore">Restore deleted boxes ({boxes.deleted})</option>}</select><select className="board-jump" aria-label="Go to a part of the board" value="" onChange={e=>{const id=e.target.value;if(id==='diagram')void fitView({padding:.08});else if(id)goTo(id)}}><option value="">Go to…</option><option value="diagram">Architecture</option>{frames.map(f=><option key={f.id} value={f.id}>{f.title}</option>)}</select></div><div className="tool-group zoom-group"><button className="tool-button" title="Zoom out" onClick={()=>{zoomOut();setZoom(z=>Math.max(10,z-10))}}><Minus size={15}/></button><span>{zoom}%</span><button className="tool-button" title="Zoom in" onClick={()=>{zoomIn();setZoom(z=>Math.min(200,z+10))}}><Plus size={15}/></button></div></div>
          <div className="reactflow-wrap" onDrop={canvasReadOnly?undefined:onDrop} onDragOver={e=>e.preventDefault()}><CostTags.Provider value={costTags}><EdgeNumbers.Provider value={edgeNumbers}><ReactFlow nodes={flowNodes} edges={edges} onNodesChange={canvasReadOnly?undefined:onFlowNodes} onEdgesChange={canvasReadOnly?undefined:onFlowEdges} onConnect={canvasReadOnly?undefined:(c:Connection)=>{recordUndo();setEdges(es=>addEdge({...c,id:`edge-${crypto.randomUUID()}`,...EDGE_STYLE},es))}} nodesDraggable={!canvasReadOnly} nodesConnectable={!canvasReadOnly} elementsSelectable={true} onNodeClick={(_,n)=>{if(isBoardId(n.id))setSelected(null);else{setSelected(n.id);boxes.select(null)}}} onNodeDoubleClick={(e,n)=>{if(!canvasReadOnly&&isBoardId(n.id))boxes.select(n.id,(e.target as Element).closest('text')?.textContent??'')}} onPaneClick={()=>{setSelected(null);boxes.select(null)}} zoomOnDoubleClick={false} nodeTypes={nodeTypes} edgeTypes={edgeTypes} fitView={nodes.length>0} fitViewOptions={{nodes:nodes.map(n=>({id:n.id})),padding:.08}} minZoom={.03} maxZoom={2} defaultEdgeOptions={{type:'smoothstep'}} deleteKeyCode={canvasReadOnly?null:['Backspace','Delete']} proOptions={{hideAttribution:true}}><Background variant={BackgroundVariant.Dots} gap={22} size={1} color="#e3e7ec"/><MiniMap pannable zoomable nodeColor={n=>(n.data as SketchNode['data']).color} maskColor="rgba(12,15,20,.78)"/><Controls showInteractive={false} fitViewOptions={{nodes:nodes.map(n=>({id:n.id}))}}/>{overlay}</ReactFlow></EdgeNumbers.Provider></CostTags.Provider>{nodes.length===0&&<div className="canvas-empty"><div className="empty-graphic"><span>+</span><div/></div><h2>Start with a blank canvas</h2><p>Drag a component from the library, or tell AI what you’re building.</p><button className="button button-secondary" onClick={()=>setComponentOpen(true)}>Browse components <Boxes size={15}/></button></div>}</div>
          <div className="canvas-status"><span>{nodes.length} components</span><span className="status-dot"/><span>{edges.length} connections</span>{score!==null&&<span className="score-chip"><Sparkles size={12}/> Design score {score}</span>}<span className="status-spacer"/>{!canvasReadOnly&&<button onClick={()=>setAiOpen(v=>!v)}><Sparkles size={13}/> AI tools <ChevronDown size={13}/></button>}</div>
          {!canvasReadOnly&&aiOpen&&<div className="ai-panel"><div className="ai-heading"><div className="ai-heading-icon"><Sparkles size={15}/></div><div><b>AI design assistant</b><small>Turn an idea into a clear system diagram</small></div><button className="icon-button" onClick={()=>setAiOpen(false)}><X size={15}/></button></div><div className="ai-modes"><button className={aiMode==='generate'?'mode-active':''} onClick={()=>aiAction('generate')}><WandSparkles size={13}/> Generate</button><button className={aiMode==='refine'?'mode-active':''} onClick={()=>aiAction('refine')}><Sparkles size={13}/> Refine</button><button className={aiMode==='score'?'mode-active':''} onClick={()=>aiAction('score')}><Check size={13}/> Score</button><button className={aiMode==='sketch'?'mode-active':''} onClick={()=>{aiAction('sketch');document.getElementById('sketch-upload')?.click()}}><FileImage size={13}/> Sketch</button></div>{aiMode==='score'?<div className="score-prompt"><span>Review the current architecture for common structural issues.</span><button className="button button-primary button-small" onClick={()=>void runAi()} disabled={busy}>{busy?<LoaderCircle className="spin" size={14}/>:<Sparkles size={14}/>} Score design</button></div>:<><textarea value={prompt} onChange={e=>setPrompt(e.target.value)} placeholder={aiMode==='refine'?'What would you like to improve? e.g. Add a cache layer and handle regional failover…':aiMode==='sketch'?'Describe the architecture in your sketch…':'Describe the system you want to design…'} rows={3}/><div className="ai-foot"><span>AI can make mistakes. Review before sharing.</span><button className="send-button" onClick={()=>void runAi()} disabled={busy||prompt.trim().length<5}>{busy?<LoaderCircle size={15} className="spin"/>:<Send size={15}/>}</button></div>{aiMode==='sketch'&&<><input id="sketch-upload" type="file" accept="image/*" hidden onChange={e=>{const f=e.target.files?.[0];if(f){setFileName(f.name);notify('Sketch loaded — add a description so AI can translate the flow.')}}}/>{fileName&&<span className="file-chip"><FileImage size={13}/>{fileName}</span>}</>}</>}</div>}
        </main>
        {!canvasReadOnly&&boxes.panel&&!selectedNode&&<BoxEditor key={boxes.panel.id} id={boxes.panel.id} title={boxes.panel.title} content={boxes.panel.content} rows={boxes.panel.rows} focus={boxes.panel.focus} edited={boxes.panel.edited} costBox={boxes.panel.id.startsWith('cost:')} nodes={boxes.models} tables={boardSchema.tables.map(t=>t.name)} workflows={boxes.workflow.flows} onChange={c=>boxes.panel&&boxes.edit(boxes.panel.id,c)} onDelete={boxes.deleteBox} onReset={()=>boxes.panel&&boxes.reset(boxes.panel.id)} onClose={()=>boxes.select(null)} onConnection={(id,c)=>{if(c.carries){recordUndo(`edge:carries:${id}`);setEdges(es=>es.map(e=>e.id===id?relabel(e,c.carries!):e))}if(c.why)boxes.setWhy(id,c.why)}} onDeleteConnection={id=>{recordUndo();setEdges(es=>es.filter(e=>e.id!==id));notify('Connection deleted.')}}/>}
        {selectedNode&&<aside className="inspector"><div className="inspector-heading"><div><span className="eyebrow-small">COMPONENT</span><h3>Details</h3></div><button className="icon-button" onClick={()=>setSelected(null)}><X size={15}/></button></div><div className="inspector-symbol" style={{'--node-color':selectedNode.data.color} as React.CSSProperties}><ComponentLogo slug={selectedNode.data.slug} label={selectedNode.data.label} category={selectedNode.data.category} size={26}/></div><label>Component name<input readOnly={canvasReadOnly} value={selectedNode.data.label} onChange={e=>{if(canvasReadOnly)return;recordUndo(`inspector:label:${selected}`);setNodes(ns=>ns.map(n=>n.id===selected?{...n,data:{...n.data,label:e.target.value}}:n))}}/></label><label>Category<input readOnly={canvasReadOnly} value={selectedNode.data.category} onChange={e=>{if(canvasReadOnly)return;recordUndo(`inspector:category:${selected}`);setNodes(ns=>ns.map(n=>n.id===selected?{...n,data:{...n.data,category:e.target.value}}:n))}}/></label><label>Notes<textarea readOnly={canvasReadOnly} value={selectedNode.data.description??''} onChange={e=>{if(canvasReadOnly)return;recordUndo(`inspector:desc:${selected}`);setNodes(ns=>ns.map(n=>n.id===selected?{...n,data:{...n.data,description:e.target.value}}:n))}} placeholder="Add a note…" rows={4}/></label><div className="inspector-meta"><span>Component ID</span><code>{selectedNode.data.slug}</code></div><NodeSchemaPanel compact name={selectedNode.data.label} id={selectedNode.id} schema={canvasSchema}/>{!canvasReadOnly&&<button className="delete-component" onClick={()=>{recordUndo();setNodes(ns=>ns.filter(n=>n.id!==selected));setEdges(es=>es.filter(e=>e.source!==selected&&e.target!==selected));setSelected(null)}}><X size={15}/> Remove component</button>}</aside>}
      </div><input id="json-import" type="file" accept=".json,application/json" hidden onChange={e=>{const f=e.target.files?.[0];if(f)importJson(f)}}/>{importOpen&&<div className="modal-backdrop" onClick={()=>setImportOpen(false)}><div className="import-modal" onClick={e=>e.stopPropagation()}><button className="modal-close" onClick={()=>setImportOpen(false)}><X size={17}/></button><div className="step-icon"><FileJson/></div><h2>Import a diagram</h2><p>Open a System Design Studio JSON file to continue editing.</p><button className="button button-primary" onClick={()=>{setImportOpen(false);document.getElementById('json-import')?.click()}}>Choose JSON file <Upload size={15}/></button></div></div>}{tour&&<div className="modal-backdrop" onClick={()=>setTour(false)}><div className="import-modal tour-modal" onClick={e=>e.stopPropagation()}><button className="modal-close" onClick={()=>setTour(false)}><X size={17}/></button><div className="step-icon"><MousePointer2/></div><div className="section-kicker">CANVAS TOUR · 1 OF 3</div><h2>Build your architecture visually</h2><p>Drag components from the library, connect them by dragging from a node handle, then refine names and notes in the inspector.</p><div className="tour-actions"><button className="button button-secondary" onClick={()=>setTour(false)}>Close tour</button><button className="button button-primary" onClick={()=>{setTour(false);setComponentOpen(true)}}>Show components <ArrowRight size={15}/></button></div></div></div>}{toast&&<div className="toast"><Check size={15}/>{toast}</div>}
    </>}
    {shareOpen && diagram.projectId && <ShareModal projectId={diagram.projectId} projectName={diagram.name} onClose={()=>setShareOpen(false)}/>}
    {costOpen&&<div className="modal-backdrop" onClick={()=>setCostOpen(false)} onKeyDown={e=>{if(e.key==='Escape')setCostOpen(false)}}><div className="agent-dialog" role="dialog" aria-modal="true" aria-label="Approximate cost" onClick={e=>e.stopPropagation()}><button className="modal-close" autoFocus aria-label="Close" onClick={()=>setCostOpen(false)}><X size={17}/></button><h2>Approximate cost</h2><CostPanel report={cost.report} error={cost.error} loading={cost.loading} onRetry={cost.retry} settings={costSettings} onChange={setCost} empty={!nodes.length}/></div></div>}
    {agentOpen&&agentSource&&<div className="modal-backdrop" onClick={()=>setAgentOpen(false)} onKeyDown={e=>{if(e.key==='Escape')setAgentOpen(false)}}><div className="agent-dialog" role="dialog" aria-modal="true" aria-label="Agent" onClick={e=>e.stopPropagation()}><button className="modal-close" autoFocus aria-label="Close" onClick={()=>setAgentOpen(false)}><X size={17}/></button><h2>Agent</h2><AgentPanel source={agentSource} origin="the canvas as it is now"/></div></div>}
    {pending&&<UnsavedDialog name={diagram.name} busy={saving} onCancel={()=>setPending(null)} onDiscard={()=>{const go=pending;setPending(null);go()}} onSave={()=>void saveCanvas().then(ok=>{if(ok){setPending(null);pending()}})}/>}
    {conflict&&<ConflictDialog busy={saving} onCancel={()=>setConflict(false)} onCopy={()=>void saveCanvas(true)} onLatest={()=>{setConflict(false);if(diagram.projectId)void openSaved(diagram.projectId).catch(()=>notify('Could not open the latest version.'))}}/>}
    {page!=='canvas'&&toast&&<div className="toast" role="status">{toast}</div>}
  </div>
}

function SampleCard({item,onOpen}:{item:typeof TEMPLATE_CARDS[number];onOpen:()=>void}) {return <article className="sample-card"><div className={`sample-art sample-${item.id}`}><span className="sample-badge">{item.badge}</span><span className="sample-emoji">{item.icon}</span><div className="mini-architecture"><i/><i/><i/><i/><i/></div></div><div className="sample-card-copy"><div><h3>{item.title}</h3><p>{item.desc}</p></div><button className="icon-button open-sample" title="Open sample" onClick={onOpen}><ArrowRight size={16}/></button></div></article>}
function LibraryPage({onOpen,onOpenPublicResult,onOpenPublicCanvas,onCanvas,onNavigate}:{onOpen:(id:string)=>void;onOpenPublicResult:(p:ProjectResponse)=>void;onOpenPublicCanvas:(p:ProjectResponse)=>void;onCanvas:()=>void;onNavigate:(to:Page)=>void}) {
  const [query,setQuery]=useState('')
  const [level,setLevel]=useState('All')
  const [publicProjects,setPublicProjects]=useState<ProjectResponse[]>([])
  useEffect(()=>{api.listPublicProjects().then(setPublicProjects,()=>undefined)},[])
  const filtered=TEMPLATE_CARDS.filter(x=>(level==='All'||x.badge===level.toUpperCase())&&x.title.toLowerCase().includes(query.toLowerCase()))
  const term=query.trim().toLowerCase()
  const filteredPublic=publicProjects.filter(p=>`${p.name} ${p.description??''} ${p.owner_username??''}`.toLowerCase().includes(term))
  return <main className="library-page">
    <div className="library-hero"><span className="eyebrow"><LayoutTemplate size={14}/> COMMUNITY LIBRARY</span><h1>Explore system designs<br/><span>from the community.</span></h1><p>Find inspiration, view public architectures shared by creators (read-only), and use templates as a starting point for your own designs.</p></div>
    <div className="library-filters"><label className="search-box"><Search size={15}/><input value={query} onChange={e=>setQuery(e.target.value)} placeholder="Search architecture designs"/></label><select value={level} onChange={e=>setLevel(e.target.value)}><option>All</option><option>Simple</option><option>Complex</option></select><select><option>Newest</option><option>Oldest</option><option>Most elements</option></select></div>
    {filteredPublic.length>0&&<section style={{marginBottom:34}}><div className="section-kicker" style={{marginBottom:12}}>PUBLIC COMMUNITY PROJECTS</div><div className="sample-grid library-grid">{filteredPublic.map(p=><article key={p.id} className="sample-card"><div className="sample-art sample-ecommerce"><span className="sample-badge"><Globe size={10}/> PUBLIC</span><span className="sample-emoji">🏗️</span><div className="mini-architecture"><i/><i/><i/><i/><i/></div></div><div className="sample-card-copy" style={{flexDirection:'column',alignItems:'stretch',gap:10}}><div><h3 style={{display:'flex',alignItems:'center',gap:8}}>{p.name}{p.access_role==='owner'&&<span className="public-badge">Yours</span>}</h3><p>{p.description||'Public system architecture'}</p><small style={{color:'#8e9eaa',fontSize:11,display:'block',marginTop:6}}>{p.owner_username?`by @${p.owner_username}`:'Community creator'}{p.versions_count>0?` · v${p.versions_count}`:''}{p.access_role==='viewer'?' · View only':''}</small></div><div style={{display:'flex',gap:8,flexWrap:'wrap'}}>{p.versions_count>0&&<button className="button button-secondary button-small" onClick={()=>onOpenPublicResult(p)}><Boxes size={13}/> {p.access_role==='owner'?'Open result':'View result'}</button>}{(p.has_canvas||p.versions_count>0)&&<button className="button button-primary button-small" onClick={()=>onOpenPublicCanvas(p)}><ArrowRight size={13}/> {p.access_role==='owner'?'Open canvas':'View canvas'}</button>}</div></div></article>)}</div></section>}
    <div className="section-kicker" style={{marginBottom:12}}>FEATURED TEMPLATES</div>
    <div className="sample-grid library-grid">{filtered.map(item=><SampleCard key={item.id} item={item} onOpen={()=>onOpen(item.id)}/>)}</div>
    <div className="community-cta"><div className="step-icon"><Sparkles/></div><div><h2>Have a design idea?</h2><p>Create your own system architecture and publish it as public to share with the community.</p></div><button className="button button-primary" onClick={onCanvas}>Start creating <ArrowRight size={15}/></button></div>
    <Footer onNavigate={onNavigate}/>
  </main>
}
function Footer({onNavigate}:{onNavigate:(to:Page)=>void}) {return <footer className="site-footer"><button className="brand" onClick={()=>onNavigate('home')}><span className="brand-mark"><Cloud size={17}/></span><span>System <span className="brand-accent">Design Studio</span></span></button><span>© 2026 System Design Studio · Architecture, made visual.</span><div><button onClick={()=>onNavigate('library')}>Community library</button><button onClick={()=>onNavigate('canvas')}>Canvas</button><button onClick={()=>onNavigate('projects')}>My projects</button></div></footer>}

export default function SketcherApp() {return <ReactFlowProvider><SketcherWorkspace/></ReactFlowProvider>}
