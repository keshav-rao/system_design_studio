import { useState } from 'react'
import { useStudioStore } from '../../../store/studioStore'
import {
  Cloud,
  Layers,
  HardDrive,
  Cpu,
  Database,
  RefreshCw,
  AlertTriangle,
  CheckCircle2,
  Activity,
  Globe,
  Radio,
} from 'lucide-react'

export default function DeploymentView() {
  const { canvasNodes } = useStudioStore()
  const [activeAZ, setActiveAZ] = useState<'both' | 'az1-only' | 'az2-failover'>('both')

  // Find components from canvasNodes to dynamically populate tiers
  const gateway = canvasNodes.find((n) => n.layer === 'gateway' || n.category === 'gateway')
  const appServer = canvasNodes.find((n) => n.layer === 'application' || n.category === 'compute')
  const cache = canvasNodes.find((n) => n.category === 'cache')
  const database = canvasNodes.find((n) => n.category === 'database')
  const storage = canvasNodes.find((n) => n.category === 'storage')

  const appReplicas = appServer?.replicas ?? 4

  return (
    <div className="w-full h-full bg-[#0B0F17] overflow-y-auto p-8 text-slate-200">
      {/* Header with AZ Health Controls */}
      <div className="max-w-6xl mx-auto mb-6">
        <div className="flex flex-col md:flex-row md:items-center justify-between border-b border-slate-800 pb-4 gap-4">
          <div>
            <div className="flex items-center gap-2 mb-1">
              <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-emerald-500/10 text-emerald-400 border border-emerald-500/30 uppercase tracking-wider font-semibold">
                Multi-AZ Topology
              </span>
              <h2 className="text-xl font-bold text-white tracking-tight">Cloud Deployment Architecture</h2>
            </div>
            <p className="text-xs text-slate-400">
              Multi-Availability Zone VPC topology with public DMZ, auto-scaled application tiers, and multi-AZ database replication.
            </p>
          </div>

          {/* Interactive Simulation Controls */}
          <div className="flex items-center gap-2">
            <span className="text-[11px] font-mono text-slate-400 mr-1">AZ Health Sim:</span>
            <button
              onClick={() => setActiveAZ('both')}
              className={`px-3 py-1.5 rounded-lg text-xs font-mono font-medium border transition-all ${
                activeAZ === 'both'
                  ? 'bg-emerald-600/30 text-emerald-300 border-emerald-500 shadow-lg'
                  : 'bg-slate-900 text-slate-400 border-slate-800 hover:bg-slate-800'
              }`}
            >
              Dual-AZ Active
            </button>
            <button
              onClick={() => setActiveAZ('az2-failover')}
              className={`px-3 py-1.5 rounded-lg text-xs font-mono font-medium border transition-all flex items-center gap-1.5 ${
                activeAZ === 'az2-failover'
                  ? 'bg-amber-600/30 text-amber-300 border-amber-500 shadow-lg'
                  : 'bg-slate-900 text-slate-400 border-slate-800 hover:bg-slate-800'
              }`}
            >
              <AlertTriangle className="w-3 h-3 text-amber-400" />
              Simulate AZ-1 Failover
            </button>
          </div>
        </div>
      </div>

      {/* Main Cloud VPC Layout */}
      <div className="max-w-6xl mx-auto space-y-6">
        {/* Top: Public Ingress & Global Edge */}
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4 items-center">
          {/* CloudWatch Telemetry Sidecar */}
          <div className="p-4 rounded-2xl bg-[#111726]/80 border border-slate-800 flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-orange-500/20 text-orange-400 flex items-center justify-center flex-shrink-0">
              <Activity className="w-5 h-5" />
            </div>
            <div>
              <p className="text-xs font-bold text-white">CloudWatch & OpenTelemetry</p>
              <p className="text-[10px] text-slate-400">Multi-AZ Metrics & Auto-Alarm Triggers</p>
              <div className="mt-1 flex items-center gap-1 text-[9px] font-mono text-emerald-400">
                <CheckCircle2 className="w-3 h-3" /> Health Status: Normal
              </div>
            </div>
          </div>

          {/* Central DNS & Application Load Balancer */}
          <div className="p-4 rounded-2xl bg-gradient-to-r from-sky-950/40 via-indigo-950/40 to-sky-950/40 border border-sky-500/40 text-center shadow-lg relative">
            <div className="flex items-center justify-center gap-2 mb-1">
              <Globe className="w-4 h-4 text-sky-400" />
              <span className="text-xs font-bold text-white tracking-wide">
                Route 53 DNS + Ingress ALB / WAF
              </span>
            </div>
            <p className="text-[10px] font-mono text-sky-300">
              {gateway?.label || 'Kong / Envoy Ingress Gateway'} · HTTPS 443
            </p>
            <div className="mt-2 flex items-center justify-center gap-4 text-[10px] font-mono text-slate-400">
              <span className="flex items-center gap-1 text-emerald-400">
                <Radio className="w-3 h-3 animate-pulse" /> AZ-1: Active
              </span>
              <span className="flex items-center gap-1 text-emerald-400">
                <Radio className="w-3 h-3 animate-pulse" /> AZ-2: Active
              </span>
            </div>
          </div>

          {/* S3 / Blob Storage */}
          <div className="p-4 rounded-2xl bg-[#111726]/80 border border-teal-500/30 flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-teal-500/20 text-teal-400 flex items-center justify-center flex-shrink-0">
              <HardDrive className="w-5 h-5" />
            </div>
            <div>
              <p className="text-xs font-bold text-white">
                {storage?.label || 'Amazon S3 / Cloudflare R2'}
              </p>
              <p className="text-[10px] text-slate-400">11 9s Durability Object Storage</p>
              <span className="text-[9px] font-mono text-teal-400 mt-1 inline-block">
                Static Media & Blob CDN
              </span>
            </div>
          </div>
        </div>

        {/* Outer Box: Cloud Region / VPC Boundary */}
        <div className="p-6 rounded-3xl bg-[#0e1626]/90 border-2 border-slate-700/80 shadow-2xl relative">
          <div className="flex items-center justify-between mb-4 pb-2 border-b border-slate-800">
            <div className="flex items-center gap-2">
              <Cloud className="w-4 h-4 text-sky-400" />
              <span className="text-xs font-mono font-bold text-white uppercase tracking-wider">
                Virtual Private Cloud (VPC) — Region: us-east-1 (10.0.0.0/16)
              </span>
            </div>
            <span className="text-[10px] font-mono text-slate-400">Dual-Stack IPv4 / IPv6</span>
          </div>

          {/* Availability Zones Split Grid */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            {/* ── AVAILABILITY ZONE 1 ────────────────────────────────────── */}
            <div
              className={`p-5 rounded-2xl border transition-all ${
                activeAZ === 'az2-failover'
                  ? 'bg-rose-950/20 border-rose-500/40 opacity-70'
                  : 'bg-[#111726]/80 border-indigo-500/40'
              }`}
            >
              <div className="flex items-center justify-between mb-4 border-b border-slate-800/80 pb-2">
                <div className="flex items-center gap-2">
                  <div
                    className={`w-2.5 h-2.5 rounded-full ${
                      activeAZ === 'az2-failover' ? 'bg-rose-500' : 'bg-emerald-400'
                    }`}
                  />
                  <h4 className="text-xs font-mono font-bold text-white">Availability Zone 1 (AZ-1a)</h4>
                </div>
                <span className="text-[10px] font-mono text-slate-400">Subnet: 10.0.1.0/24</span>
              </div>

              {/* Tier 1: Application Tier (ASG Instance) */}
              <div className="space-y-3">
                <div className="p-3.5 rounded-xl bg-[#161f33] border border-blue-500/30">
                  <div className="flex items-center justify-between mb-1">
                    <span className="text-[10px] font-mono uppercase tracking-wider text-blue-400 font-bold flex items-center gap-1.5">
                      <Cpu className="w-3.5 h-3.5" /> App Tier (Auto-Scaling Group)
                    </span>
                    <span className="text-[10px] font-mono text-slate-300 px-1.5 py-0.5 rounded bg-blue-900/40 border border-blue-500/40">
                      ×{Math.ceil(appReplicas / 2)} Pods
                    </span>
                  </div>
                  <p className="text-xs font-semibold text-white">
                    {appServer?.label || 'FastAPI Microservice Cluster'}
                  </p>
                  <p className="text-[10px] font-mono text-slate-400 mt-1">
                    Docker / ECS Container Instances · Port 8000
                  </p>
                </div>

                {/* Tier 2: In-Memory Cache (Redis Node A) */}
                <div className="p-3.5 rounded-xl bg-[#1a1c29] border border-amber-500/30">
                  <div className="flex items-center justify-between mb-1">
                    <span className="text-[10px] font-mono uppercase tracking-wider text-amber-400 font-bold flex items-center gap-1.5">
                      <Layers className="w-3.5 h-3.5" /> ElastiCache Cluster Node
                    </span>
                    <span className="text-[10px] font-mono text-amber-300">Cluster Primary</span>
                  </div>
                  <p className="text-xs font-semibold text-white">
                    {cache?.label || 'Redis Cluster Node 01'}
                  </p>
                  <p className="text-[10px] font-mono text-slate-400 mt-1">
                    Port 6379 · In-Memory LRU Cache
                  </p>
                </div>

                {/* Tier 3: Relational DB Primary (Master) */}
                <div
                  className={`p-3.5 rounded-xl border transition-all ${
                    activeAZ === 'az2-failover'
                      ? 'bg-rose-950/40 border-rose-500/50'
                      : 'bg-[#13241b] border-emerald-500/40'
                  }`}
                >
                  <div className="flex items-center justify-between mb-1">
                    <span className="text-[10px] font-mono uppercase tracking-wider text-emerald-400 font-bold flex items-center gap-1.5">
                      <Database className="w-3.5 h-3.5" /> Amazon RDS Primary
                    </span>
                    <span className="text-[10px] font-mono text-white px-2 py-0.5 rounded bg-emerald-700/60 font-bold">
                      [M] Primary (R/W)
                    </span>
                  </div>
                  <p className="text-xs font-semibold text-white">
                    {database?.label || 'PostgreSQL Enterprise Engine'}
                  </p>
                  <p className="text-[10px] font-mono text-slate-400 mt-1">
                    Port 5432 · Multi-AZ EBS Storage
                  </p>
                </div>
              </div>
            </div>

            {/* ── AVAILABILITY ZONE 2 ────────────────────────────────────── */}
            <div className="p-5 rounded-2xl bg-[#111726]/80 border border-indigo-500/40">
              <div className="flex items-center justify-between mb-4 border-b border-slate-800/80 pb-2">
                <div className="flex items-center gap-2">
                  <div className="w-2.5 h-2.5 rounded-full bg-emerald-400" />
                  <h4 className="text-xs font-mono font-bold text-white">Availability Zone 2 (AZ-1b)</h4>
                </div>
                <span className="text-[10px] font-mono text-slate-400">Subnet: 10.0.2.0/24</span>
              </div>

              {/* Tier 1: Application Tier (ASG Instance) */}
              <div className="space-y-3">
                <div className="p-3.5 rounded-xl bg-[#161f33] border border-blue-500/30">
                  <div className="flex items-center justify-between mb-1">
                    <span className="text-[10px] font-mono uppercase tracking-wider text-blue-400 font-bold flex items-center gap-1.5">
                      <Cpu className="w-3.5 h-3.5" /> App Tier (Auto-Scaling Group)
                    </span>
                    <span className="text-[10px] font-mono text-slate-300 px-1.5 py-0.5 rounded bg-blue-900/40 border border-blue-500/40">
                      ×{Math.floor(appReplicas / 2) || 1} Pods
                    </span>
                  </div>
                  <p className="text-xs font-semibold text-white">
                    {appServer?.label || 'FastAPI Microservice Cluster'}
                  </p>
                  <p className="text-[10px] font-mono text-slate-400 mt-1">
                    Docker / ECS Container Instances · Port 8000
                  </p>
                </div>

                {/* Tier 2: In-Memory Cache (Redis Node B) */}
                <div className="p-3.5 rounded-xl bg-[#1a1c29] border border-amber-500/30">
                  <div className="flex items-center justify-between mb-1">
                    <span className="text-[10px] font-mono uppercase tracking-wider text-amber-400 font-bold flex items-center gap-1.5">
                      <Layers className="w-3.5 h-3.5" /> ElastiCache Cluster Node
                    </span>
                    <span className="text-[10px] font-mono text-amber-300">Cluster Secondary</span>
                  </div>
                  <p className="text-xs font-semibold text-white">
                    {cache?.label || 'Redis Cluster Node 02'}
                  </p>
                  <p className="text-[10px] font-mono text-slate-400 mt-1">
                    Port 6379 · In-Memory LRU Cache
                  </p>
                </div>

                {/* Tier 3: Relational DB Standby Replica */}
                <div
                  className={`p-3.5 rounded-xl border transition-all ${
                    activeAZ === 'az2-failover'
                      ? 'bg-emerald-950/60 border-emerald-500 ring-2 ring-emerald-500/50'
                      : 'bg-[#15201d] border-slate-700'
                  }`}
                >
                  <div className="flex items-center justify-between mb-1">
                    <span className="text-[10px] font-mono uppercase tracking-wider text-emerald-400 font-bold flex items-center gap-1.5">
                      <Database className="w-3.5 h-3.5" /> Amazon RDS Standby
                    </span>
                    <span
                      className={`text-[10px] font-mono px-2 py-0.5 rounded font-bold ${
                        activeAZ === 'az2-failover'
                          ? 'bg-emerald-600 text-white animate-pulse'
                          : 'bg-slate-800 text-slate-400'
                      }`}
                    >
                      {activeAZ === 'az2-failover' ? '[PROMOTED] Primary' : '[S] Sync Standby'}
                    </span>
                  </div>
                  <p className="text-xs font-semibold text-white">
                    {database?.label || 'PostgreSQL Enterprise Engine'}
                  </p>
                  <p className="text-[10px] font-mono text-slate-400 mt-1">
                    Synchronous Block-Level Replication · Zero RPO
                  </p>
                </div>
              </div>
            </div>
          </div>

          {/* Cross-AZ Replication Bar */}
          <div className="mt-4 p-3 rounded-xl bg-slate-900/90 border border-slate-800 flex flex-col md:flex-row items-center justify-between text-[11px] font-mono text-slate-400 gap-2">
            <div className="flex items-center gap-2 text-indigo-400">
              <RefreshCw className="w-3.5 h-3.5 animate-spin" />
              <span>Cross-AZ Synchronous DB Replication Active (sub-millisecond fiber link)</span>
            </div>
            <div className="flex items-center gap-3">
              <span>Failover Strategy: Automatic DNS Switch</span>
              <span className="text-emerald-400 font-bold">RPO = 0 · RTO &lt; 30s</span>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
