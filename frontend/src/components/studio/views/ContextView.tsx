import { useMemo } from 'react'
import { useStudioStore } from '../../../store/studioStore'
import {
  Users,
  ShieldAlert,
  CreditCard,
  Bell,
  KeyRound,
  ArrowRight,
  Globe,
  Database,
  Cpu,
  Layers,
} from 'lucide-react'

export default function ContextView() {
  const { canvasNodes, activeProject, activeDesign } = useStudioStore()

  // Group nodes by layer for the system summary
  const layerCounts = useMemo(() => {
    const counts: Record<string, number> = {}
    for (const n of canvasNodes) {
      counts[n.layer] = (counts[n.layer] || 0) + 1
    }
    return counts
  }, [canvasNodes])

  const systemName = activeProject?.name || 'Enterprise System Platform'
  const appDescription =
    activeProject?.description ||
    'High-throughput distributed application platform providing real-time user experiences.'

  return (
    <div className="w-full h-full bg-[#0B0F17] overflow-y-auto p-8 text-slate-200">
      {/* Header Banner */}
      <div className="max-w-6xl mx-auto mb-8">
        <div className="flex items-center justify-between border-b border-slate-800 pb-4">
          <div>
            <div className="flex items-center gap-2 mb-1">
              <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-indigo-500/10 text-indigo-400 border border-indigo-500/30 uppercase tracking-wider font-semibold">
                C4 Level 1
              </span>
              <h2 className="text-xl font-bold text-white tracking-tight">System Context Architecture</h2>
            </div>
            <p className="text-xs text-slate-400">
              High-level boundary map visualizing external personas, core system scope, and 3rd-party dependencies.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <span className="text-xs font-mono text-slate-400">
              Active Components: <strong className="text-indigo-400">{canvasNodes.length}</strong>
            </span>
          </div>
        </div>
      </div>

      {/* C4 Context Diagram Grid */}
      <div className="max-w-6xl mx-auto grid grid-cols-1 lg:grid-cols-12 gap-8 items-center">
        {/* Left Column: Personas & Clients (3 cols) */}
        <div className="lg:col-span-3 space-y-4">
          <div className="text-[11px] font-mono font-semibold text-slate-400 uppercase tracking-wider mb-2">
            Users & Actors
          </div>

          {/* Persona 1: End Users */}
          <div className="p-4 rounded-2xl bg-[#111726]/90 border border-sky-500/30 shadow-lg hover:border-sky-500/60 transition-all">
            <div className="flex items-center gap-3 mb-2">
              <div className="w-9 h-9 rounded-xl bg-sky-500/20 text-sky-400 flex items-center justify-center">
                <Users className="w-5 h-5" />
              </div>
              <div>
                <h4 className="text-sm font-semibold text-white">End Users</h4>
                <p className="text-[10px] font-mono text-sky-400">Web & Mobile Clients</p>
              </div>
            </div>
            <p className="text-xs text-slate-400 leading-relaxed">
              Consumes application features, browses feeds, submits transactions, and receives real-time notifications.
            </p>
            <div className="mt-3 flex items-center justify-between text-[10px] font-mono text-slate-500 pt-2 border-t border-slate-800/80">
              <span>Protocol: HTTPS / WSS</span>
              <span className="text-sky-400">Direct Ingress</span>
            </div>
          </div>

          {/* Persona 2: Operators / Administrators */}
          <div className="p-4 rounded-2xl bg-[#111726]/90 border border-slate-700/80 shadow-lg hover:border-slate-600 transition-all">
            <div className="flex items-center gap-3 mb-2">
              <div className="w-9 h-9 rounded-xl bg-purple-500/20 text-purple-400 flex items-center justify-center">
                <ShieldAlert className="w-5 h-5" />
              </div>
              <div>
                <h4 className="text-sm font-semibold text-white">Operations & Admin</h4>
                <p className="text-[10px] font-mono text-purple-400">Internal Staff</p>
              </div>
            </div>
            <p className="text-xs text-slate-400 leading-relaxed">
              Monitors platform telemetry, configures system flags, reviews audit logs, and handles customer escalations.
            </p>
            <div className="mt-3 flex items-center justify-between text-[10px] font-mono text-slate-500 pt-2 border-t border-slate-800/80">
              <span>Protocol: HTTPS / mTLS</span>
              <span className="text-purple-400">Admin Portal</span>
            </div>
          </div>
        </div>

        {/* Center Column: System Boundary (6 cols) */}
        <div className="lg:col-span-6 relative">
          <div className="p-6 rounded-3xl bg-[#0f172a]/95 border-2 border-indigo-500/50 shadow-2xl relative overflow-hidden backdrop-blur-md">
            {/* System Boundary Header */}
            <div className="flex items-center justify-between mb-4 border-b border-indigo-900/60 pb-3">
              <div className="flex items-center gap-2">
                <div className="w-3 h-3 rounded-full bg-indigo-500 animate-pulse" />
                <span className="text-[10px] font-mono font-bold uppercase tracking-wider text-indigo-400">
                  System Boundary
                </span>
              </div>
              <span className="text-[10px] font-mono text-slate-400">
                Design Version: v{activeDesign?.version_number ?? 1}
              </span>
            </div>

            <div className="mb-4">
              <h3 className="text-lg font-bold text-white mb-1">{systemName}</h3>
              <p className="text-xs text-slate-300 leading-relaxed">{appDescription}</p>
            </div>

            {/* Internal Architecture Subsystems */}
            <div className="space-y-3 my-4">
              <div className="text-[10px] font-mono text-slate-400 uppercase tracking-wide">
                Internal Subsystems & Containers ({canvasNodes.length})
              </div>

              <div className="grid grid-cols-2 gap-2.5">
                <div className="p-3 rounded-xl bg-[#111726] border border-slate-800 flex items-start gap-2.5">
                  <Globe className="w-4 h-4 text-sky-400 mt-0.5" />
                  <div>
                    <p className="text-xs font-semibold text-slate-200">Edge & Ingress Tier</p>
                    <p className="text-[10px] text-slate-400">
                      {layerCounts.edge || 1} Edge · {layerCounts.gateway || 1} Gateway
                    </p>
                  </div>
                </div>

                <div className="p-3 rounded-xl bg-[#111726] border border-slate-800 flex items-start gap-2.5">
                  <Cpu className="w-4 h-4 text-indigo-400 mt-0.5" />
                  <div>
                    <p className="text-xs font-semibold text-slate-200">Application Tier</p>
                    <p className="text-[10px] text-slate-400">
                      {layerCounts.application || 1} Microservices
                    </p>
                  </div>
                </div>

                <div className="p-3 rounded-xl bg-[#111726] border border-slate-800 flex items-start gap-2.5">
                  <Database className="w-4 h-4 text-emerald-400 mt-0.5" />
                  <div>
                    <p className="text-xs font-semibold text-slate-200">State & Storage</p>
                    <p className="text-[10px] text-slate-400">
                      {layerCounts.data || 1} Databases · {layerCounts.cache || 1} Caches
                    </p>
                  </div>
                </div>

                <div className="p-3 rounded-xl bg-[#111726] border border-slate-800 flex items-start gap-2.5">
                  <Layers className="w-4 h-4 text-amber-400 mt-0.5" />
                  <div>
                    <p className="text-xs font-semibold text-slate-200">Async & Stream</p>
                    <p className="text-[10px] text-slate-400">
                      {layerCounts.async || 1} Message Queues
                    </p>
                  </div>
                </div>
              </div>
            </div>

            {/* Ingress / Egress Flow Arrows */}
            <div className="mt-4 pt-3 border-t border-slate-800/80 flex items-center justify-between text-[11px] font-mono text-slate-400">
              <span className="flex items-center gap-1 text-sky-400">
                <ArrowRight className="w-3.5 h-3.5" /> Ingress via TLS 1.3
              </span>
              <span className="flex items-center gap-1 text-emerald-400">
                Egress via Encrypted APIs <ArrowRight className="w-3.5 h-3.5" />
              </span>
            </div>
          </div>
        </div>

        {/* Right Column: External Systems (3 cols) */}
        <div className="lg:col-span-3 space-y-4">
          <div className="text-[11px] font-mono font-semibold text-slate-400 uppercase tracking-wider mb-2">
            External Integrations
          </div>

          {/* External System 1: Identity & Auth */}
          <div className="p-4 rounded-2xl bg-[#111726]/90 border border-slate-700/80 shadow-lg hover:border-slate-600 transition-all">
            <div className="flex items-center gap-3 mb-2">
              <div className="w-9 h-9 rounded-xl bg-violet-500/20 text-violet-400 flex items-center justify-center">
                <KeyRound className="w-5 h-5" />
              </div>
              <div>
                <h4 className="text-sm font-semibold text-white">Identity Provider</h4>
                <p className="text-[10px] font-mono text-violet-400">OAuth2 / OIDC</p>
              </div>
            </div>
            <p className="text-xs text-slate-400 leading-relaxed">
              Validates federated tokens (Google, Apple, Auth0), manages SSO policies, and issues JWT claims.
            </p>
          </div>

          {/* External System 2: Payment Gateway */}
          <div className="p-4 rounded-2xl bg-[#111726]/90 border border-slate-700/80 shadow-lg hover:border-slate-600 transition-all">
            <div className="flex items-center gap-3 mb-2">
              <div className="w-9 h-9 rounded-xl bg-emerald-500/20 text-emerald-400 flex items-center justify-center">
                <CreditCard className="w-5 h-5" />
              </div>
              <div>
                <h4 className="text-sm font-semibold text-white">Payment Gateway</h4>
                <p className="text-[10px] font-mono text-emerald-400">Stripe / Adyen</p>
              </div>
            </div>
            <p className="text-xs text-slate-400 leading-relaxed">
              Processes credit card checkouts, manages subscription recurring billing, and fires asynchronous webhooks.
            </p>
          </div>

          {/* External System 3: Push Notifications */}
          <div className="p-4 rounded-2xl bg-[#111726]/90 border border-slate-700/80 shadow-lg hover:border-slate-600 transition-all">
            <div className="flex items-center gap-3 mb-2">
              <div className="w-9 h-9 rounded-xl bg-pink-500/20 text-pink-400 flex items-center justify-center">
                <Bell className="w-5 h-5" />
              </div>
              <div>
                <h4 className="text-sm font-semibold text-white">Push & SMS Gateway</h4>
                <p className="text-[10px] font-mono text-pink-400">FCM / APNs / Twilio</p>
              </div>
            </div>
            <p className="text-xs text-slate-400 leading-relaxed">
              Dispatches transactional SMS, push notifications, and email alerts to mobile and desktop subscribers.
            </p>
          </div>
        </div>
      </div>
    </div>
  )
}
