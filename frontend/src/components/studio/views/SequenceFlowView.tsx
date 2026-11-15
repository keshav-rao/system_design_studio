import { useState, useEffect } from 'react'
import { useStudioStore } from '../../../store/studioStore'
import {
  Play,
  Pause,
  RotateCcw,
  ChevronLeft,
  ChevronRight,
  Code,
  Copy,
  Check,
  CheckCircle2,
  ArrowRight,
  Terminal,
} from 'lucide-react'

interface FlowStep {
  step: number
  source: string
  target: string
  action: string
  protocol: string
  payload: string
  description: string
}

export default function SequenceFlowView() {
  const { canvasNodes } = useStudioStore()
  const [currentStep, setCurrentStep] = useState<number>(0)
  const [isPlaying, setIsPlaying] = useState<boolean>(false)
  const [copiedMermaid, setCopiedMermaid] = useState<boolean>(false)

  // Find components to dynamically label participants
  const gateway = canvasNodes.find((n) => n.layer === 'gateway' || n.category === 'gateway')
  const appServer = canvasNodes.find((n) => n.layer === 'application' || n.category === 'compute')
  const cache = canvasNodes.find((n) => n.category === 'cache')
  const database = canvasNodes.find((n) => n.category === 'database')
  const queue = canvasNodes.find((n) => n.category === 'queue' || n.category === 'streaming')
  const worker = canvasNodes.find((n) => n.layer === 'async' && n.id !== queue?.id)

  const steps: FlowStep[] = [
    {
      step: 1,
      source: 'Client (Web/Mobile)',
      target: gateway?.label || 'API Gateway',
      action: 'Submit Transaction / API Request',
      protocol: 'HTTPS / TLS 1.3',
      payload: '{ "action": "submit_order", "items": [101, 102], "auth": "Bearer eyJ..." }',
      description: 'Client dispatches encrypted HTTPS request with user authorization header.',
    },
    {
      step: 2,
      source: gateway?.label || 'API Gateway',
      target: gateway?.label || 'API Gateway',
      action: 'Rate Limiting & Token Introspection',
      protocol: 'Internal Token Verification',
      payload: '{ "token_valid": true, "user_id": "usr_9981", "remaining_quota": 48 }',
      description: 'Gateway inspects rate limits and verifies HMAC/RSA token validity.',
    },
    {
      step: 3,
      source: gateway?.label || 'API Gateway',
      target: appServer?.label || 'Application Server',
      action: 'Forward Authorized Request',
      protocol: 'gRPC / HTTP/2',
      payload: '{ "user_id": "usr_9981", "payload": { "items": [101, 102] } }',
      description: 'Reverse proxy forwards request to app cluster over high-speed VPC link.',
    },
    {
      step: 4,
      source: appServer?.label || 'Application Server',
      target: cache?.label || 'Redis Cache',
      action: 'Query Session & Hot Profile State',
      protocol: 'TCP / RESP',
      payload: 'GET user:usr_9981:session',
      description: 'App service checks in-memory cache to verify active session and idempotency token.',
    },
    {
      step: 5,
      source: appServer?.label || 'Application Server',
      target: database?.label || 'PostgreSQL Primary',
      action: 'Transactional ACID Write & Balance Update',
      protocol: 'PostgreSQL Wire / TLS',
      payload: 'BEGIN; UPDATE accounts SET balance = balance - 50...; INSERT INTO orders...; COMMIT;',
      description: 'App service executes serializable transactional writes to persistent storage.',
    },
    {
      step: 6,
      source: appServer?.label || 'Application Server',
      target: queue?.label || 'Kafka / Message Broker',
      action: 'Publish OrderCreated Event',
      protocol: 'Kafka Binary / TCP',
      payload: '{ "event": "order.created", "order_id": "ord_5521", "timestamp": 1794758221 }',
      description: 'App service publishes event to partitioned topic for asynchronous downstream processing.',
    },
    {
      step: 7,
      source: queue?.label || 'Kafka / Message Broker',
      target: worker?.label || 'Async Task Worker',
      action: 'Consume Event & Dispatch Notification',
      protocol: 'AMQP / Consumer Poll',
      payload: 'Ack message offset 184920; Deliver Push Notification to FCM/APNs',
      description: 'Background worker consumes event, triggers payment settlement, and fires external push alert.',
    },
  ]

  // Auto-play timer
  useEffect(() => {
    let interval: any = null
    if (isPlaying) {
      interval = setInterval(() => {
        setCurrentStep((prev) => {
          if (prev >= steps.length - 1) {
            setIsPlaying(false)
            return prev
          }
          return prev + 1
        })
      }, 2500)
    }
    return () => {
      if (interval) clearInterval(interval)
    }
  }, [isPlaying, steps.length])

  // Deterministic Mermaid generation
  const mermaidDiagram = `sequenceDiagram
  autonumber
  actor Client as Web/Mobile Client
  participant GW as ${gateway?.label || 'API Gateway'}
  participant App as ${appServer?.label || 'Application Server'}
  participant Cache as ${cache?.label || 'Redis Cache'}
  participant DB as ${database?.label || 'PostgreSQL Database'}
  participant MQ as ${queue?.label || 'Kafka / Message Broker'}
  participant Worker as ${worker?.label || 'Async Worker'}

  Client->>GW: 1. HTTPS POST /api/v1/transaction
  Note over GW: 2. Rate limit check & JWT verify
  GW->>App: 3. Forward request (gRPC)
  App->>Cache: 4. Check session / state (RESP)
  Cache-->>App: Session valid
  App->>DB: 5. Transactional Write (SQL BEGIN...COMMIT)
  DB-->>App: Commit Confirmed
  App->>MQ: 6. Publish Event (Kafka Produce)
  MQ-->>Worker: 7. Event Consumer Poll & Process
  App-->>GW: HTTP 200 OK (Transaction Complete)
  GW-->>Client: Return JSON response
`

  const handleCopyMermaid = () => {
    navigator.clipboard.writeText(mermaidDiagram)
    setCopiedMermaid(true)
    setTimeout(() => setCopiedMermaid(false), 2000)
  }

  const activeStepData = steps[currentStep]

  return (
    <div className="w-full h-full bg-[#0B0F17] overflow-y-auto p-8 text-slate-200">
      {/* Header */}
      <div className="max-w-6xl mx-auto mb-6">
        <div className="flex flex-col md:flex-row md:items-center justify-between border-b border-slate-800 pb-4 gap-4">
          <div>
            <div className="flex items-center gap-2 mb-1">
              <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-violet-500/10 text-violet-400 border border-violet-500/30 uppercase tracking-wider font-semibold">
                Transaction Lifecycle
              </span>
              <h2 className="text-xl font-bold text-white tracking-tight">Sequence & Event Flow</h2>
            </div>
            <p className="text-xs text-slate-400">
              Interactive step-through sequence trace illustrating request ingress, caching, persistence, and event-driven async handoffs.
            </p>
          </div>

          {/* Stepper Controls */}
          <div className="flex items-center gap-2">
            <button
              onClick={() => setCurrentStep((prev) => Math.max(0, prev - 1))}
              disabled={currentStep === 0}
              className="p-2 rounded-lg bg-slate-900 border border-slate-800 text-slate-300 hover:bg-slate-800 disabled:opacity-40 transition-all"
              title="Previous Step"
            >
              <ChevronLeft className="w-4 h-4" />
            </button>

            <button
              onClick={() => setIsPlaying((p) => !p)}
              className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-mono font-medium border transition-all ${
                isPlaying
                  ? 'bg-amber-600/30 text-amber-300 border-amber-500'
                  : 'bg-indigo-600 text-white border-indigo-500 hover:bg-indigo-500'
              }`}
            >
              {isPlaying ? <Pause className="w-3.5 h-3.5" /> : <Play className="w-3.5 h-3.5" />}
              <span>{isPlaying ? 'Pause' : 'Auto Play'}</span>
            </button>

            <button
              onClick={() => setCurrentStep((prev) => Math.min(steps.length - 1, prev + 1))}
              disabled={currentStep === steps.length - 1}
              className="p-2 rounded-lg bg-slate-900 border border-slate-800 text-slate-300 hover:bg-slate-800 disabled:opacity-40 transition-all"
              title="Next Step"
            >
              <ChevronRight className="w-4 h-4" />
            </button>

            <button
              onClick={() => {
                setCurrentStep(0)
                setIsPlaying(false)
              }}
              className="p-2 rounded-lg bg-slate-900 border border-slate-800 text-slate-400 hover:text-white hover:bg-slate-800 transition-all"
              title="Reset Flow"
            >
              <RotateCcw className="w-4 h-4" />
            </button>
          </div>
        </div>
      </div>

      <div className="max-w-6xl mx-auto space-y-6">
        {/* Step Progress Scrubber */}
        <div className="grid grid-cols-2 sm:grid-cols-4 md:grid-cols-7 gap-2">
          {steps.map((s, idx) => (
            <button
              key={s.step}
              onClick={() => {
                setCurrentStep(idx)
                setIsPlaying(false)
              }}
              className={`p-2.5 rounded-xl text-left border transition-all ${
                idx === currentStep
                  ? 'bg-indigo-950/60 border-indigo-500 ring-2 ring-indigo-500/40 text-white'
                  : idx < currentStep
                  ? 'bg-slate-900/60 border-emerald-500/40 text-slate-300'
                  : 'bg-slate-900/40 border-slate-800 text-slate-500 hover:border-slate-700'
              }`}
            >
              <div className="flex items-center justify-between mb-1">
                <span className="text-[10px] font-mono font-bold">Step {s.step}</span>
                {idx < currentStep ? (
                  <CheckCircle2 className="w-3 h-3 text-emerald-400" />
                ) : (
                  <span className="w-1.5 h-1.5 rounded-full bg-slate-600" />
                )}
              </div>
              <p className="text-[11px] font-medium truncate">{s.action}</p>
            </button>
          ))}
        </div>

        {/* Active Step High-Contrast Focus Card */}
        <div className="p-6 rounded-3xl bg-[#111726]/90 border border-indigo-500/50 shadow-2xl relative overflow-hidden">
          <div className="flex items-center justify-between border-b border-slate-800 pb-3 mb-4">
            <div className="flex items-center gap-2">
              <span className="text-xs font-mono font-bold px-2 py-0.5 rounded bg-indigo-600 text-white">
                Step {activeStepData.step} of {steps.length}
              </span>
              <span className="text-sm font-semibold text-white">{activeStepData.action}</span>
            </div>
            <span className="text-xs font-mono text-indigo-400 font-medium">
              Protocol: {activeStepData.protocol}
            </span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-6 items-center">
            {/* Sender */}
            <div className="p-4 rounded-2xl bg-slate-900 border border-slate-800">
              <span className="text-[10px] font-mono uppercase tracking-wider text-slate-400">Source Entity</span>
              <p className="text-sm font-bold text-white mt-1">{activeStepData.source}</p>
              <p className="text-[10px] font-mono text-indigo-400 mt-0.5">Dispatches Request</p>
            </div>

            {/* Interaction Arrow */}
            <div className="flex flex-col items-center justify-center text-center">
              <div className="flex items-center gap-2 text-indigo-400 font-mono text-xs mb-1">
                <span>{activeStepData.protocol}</span>
                <ArrowRight className="w-4 h-4 animate-pulse" />
              </div>
              <span className="text-[10px] text-slate-400 max-w-[200px] leading-tight">
                {activeStepData.description}
              </span>
            </div>

            {/* Receiver */}
            <div className="p-4 rounded-2xl bg-slate-900 border border-slate-800">
              <span className="text-[10px] font-mono uppercase tracking-wider text-slate-400">Target Entity</span>
              <p className="text-sm font-bold text-white mt-1">{activeStepData.target}</p>
              <p className="text-[10px] font-mono text-emerald-400 mt-0.5">Awaits / Processes</p>
            </div>
          </div>

          {/* Payload Preview */}
          <div className="mt-5 p-4 rounded-2xl bg-[#0B0F17] border border-slate-800 font-mono text-xs">
            <div className="flex items-center justify-between text-[10px] text-slate-400 mb-2 border-b border-slate-800/80 pb-1">
              <span className="flex items-center gap-1.5 text-slate-300">
                <Terminal className="w-3.5 h-3.5 text-indigo-400" /> Wire Payload Inspection
              </span>
              <span className="text-slate-500">JSON / Wire Format</span>
            </div>
            <pre className="text-emerald-400 overflow-x-auto whitespace-pre-wrap">
              {activeStepData.payload}
            </pre>
          </div>
        </div>

        {/* Deterministic Mermaid Diagram Tab */}
        <div className="p-5 rounded-2xl bg-[#111726]/80 border border-slate-800">
          <div className="flex items-center justify-between mb-3">
            <div className="flex items-center gap-2">
              <Code className="w-4 h-4 text-indigo-400" />
              <h4 className="text-xs font-mono font-bold text-white uppercase tracking-wider">
                Mermaid Sequence Syntax (Diagram-as-Code)
              </h4>
            </div>
            <button
              onClick={handleCopyMermaid}
              className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-900 border border-slate-700 text-xs font-mono text-slate-300 hover:text-white hover:bg-slate-800 transition-all"
            >
              {copiedMermaid ? (
                <>
                  <Check className="w-3.5 h-3.5 text-emerald-400" />
                  <span className="text-emerald-400">Copied!</span>
                </>
              ) : (
                <>
                  <Copy className="w-3.5 h-3.5 text-slate-400" />
                  <span>Copy Mermaid</span>
                </>
              )}
            </button>
          </div>
          <pre className="p-3.5 rounded-xl bg-[#0B0F17] border border-slate-800 text-[11px] font-mono text-slate-300 overflow-x-auto">
            {mermaidDiagram}
          </pre>
        </div>
      </div>
    </div>
  )
}
