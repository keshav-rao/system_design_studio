import { useState, useEffect, useMemo } from 'react'
import { useStudioStore } from '../../../store/studioStore'
import { api } from '../../../api/client'
import type {
  ArchitectureCostReport,
  CloudProvider,
  WorkloadInput,
} from '../../../types/api'
import {
  DollarSign,
  TrendingDown,
  Sparkles,
  Server,
  Database,
  Layers,
  HardDrive,
  Globe,
  Sliders,
  CheckCircle2,
  RefreshCw,
} from 'lucide-react'

export default function CostTab() {
  const { canvasNodes, activeProject } = useStudioStore()

  // Workload state
  const [registeredUsers, setRegisteredUsers] = useState<number>(100_000)
  const [readRatio, setReadRatio] = useState<number>(0.80)
  const [cacheHitRate, setCacheHitRate] = useState<number>(0.85)
  const [selectedProvider, setSelectedProvider] = useState<CloudProvider>('aws')
  const [costReport, setCostReport] = useState<ArchitectureCostReport | null>(null)
  const [loading, setLoading] = useState<boolean>(false)
  const [showSliders, setShowSliders] = useState<boolean>(false)

  // Derived mathematical workload metrics for immediate local preview
  const localMetrics = useMemo(() => {
    const dau = Math.max(1, Math.round(registeredUsers * 0.15))
    const pcu = Math.max(1, Math.round(dau * 0.10))
    const peakRps = Math.max(1, Math.round((pcu * 12.0) / 60.0))
    const readRps = Math.round(peakRps * readRatio)
    const writeRps = Math.round(peakRps * (1 - readRatio))
    const dbReadRps = Math.round(readRps * (1 - cacheHitRate))
    const workingSetGb = Math.max(0.5, Math.round(((dau * 1.5 * 4.0 * 1024 * 1.25) / (1024 ** 3)) * 10) / 10)
    const monthlyRequests = pcu * (12 / 60) * 3600 * 12 * 30
    const monthlyEgressGb = Math.max(1, Math.round((monthlyRequests * 8.0) / (1024 * 1024)))

    return {
      dau,
      pcu,
      peakRps,
      readRps,
      writeRps,
      dbReadRps,
      workingSetGb,
      monthlyEgressGb,
    }
  }, [registeredUsers, readRatio, cacheHitRate])

  // Fetch or calculate cost report
  useEffect(() => {
    if (!activeProject || canvasNodes.length === 0) return

    let cancelled = false
    const fetchCost = async () => {
      setLoading(true)
      try {
        const workload: WorkloadInput = {
          registered_users: registeredUsers,
          read_ratio: readRatio,
          cache_hit_rate: cacheHitRate,
        }
        const report = await api.getCostReport(activeProject.id, {
          workload,
          provider: selectedProvider,
        })
        if (!cancelled) {
          setCostReport(report)
        }
      } catch (err) {
        console.warn('Could not fetch backend cost report, using client estimates:', err)
      } finally {
        if (!cancelled) setLoading(false)
      }
    }

    fetchCost()
    return () => {
      cancelled = true
    }
  }, [activeProject, canvasNodes, registeredUsers, readRatio, cacheHitRate, selectedProvider])

  // Fallback calculations if no backend response
  const displayTotal = useMemo(() => {
    if (costReport) return costReport.monthly_total_usd
    // Client-side fallback estimation
    let total = 0
    for (const n of canvasNodes) {
      const rep = n.replicas || 1
      if (n.category === 'database') total += rep * 140
      else if (n.category === 'cache') total += rep * 45
      else if (n.category === 'compute') total += rep * 75
      else if (n.category === 'gateway') total += rep * 50
      else total += rep * 30
    }
    total += localMetrics.monthlyEgressGb * 0.09
    return Math.round(total)
  }, [costReport, canvasNodes, localMetrics])

  if (canvasNodes.length === 0) {
    return (
      <div className="flex-1 flex flex-col items-center justify-center p-6 text-center space-y-3">
        <DollarSign className="w-8 h-8 text-slate-600" />
        <p className="text-sm font-semibold text-slate-400">No components on canvas</p>
        <p className="text-xs text-slate-500">Add components to run workload capacity & FinOps pricing.</p>
      </div>
    )
  }

  return (
    <div className="flex-1 overflow-y-auto p-4 space-y-4 text-sm text-slate-200">
      {/* ── Top Header & Grand Total ─────────────────────────────────────── */}
      <div className="p-4 rounded-2xl bg-gradient-to-br from-indigo-950/70 via-slate-900 to-emerald-950/40 border border-indigo-500/30 shadow-xl">
        <div className="flex items-center justify-between mb-2">
          <div className="flex items-center gap-2">
            <DollarSign className="w-4 h-4 text-emerald-400" />
            <span className="text-xs font-mono font-bold uppercase tracking-wider text-emerald-400">
              Estimated Monthly Infrastructure Spend
            </span>
          </div>
          {loading && <RefreshCw className="w-3.5 h-3.5 text-indigo-400 animate-spin" />}
        </div>

        <div className="flex items-baseline gap-2">
          <div className="text-3xl font-extrabold text-white font-mono tracking-tight">
            ${displayTotal.toLocaleString(undefined, { minimumFractionDigits: 0, maximumFractionDigits: 0 })}
          </div>
          <span className="text-xs text-slate-400 font-mono">USD / month</span>
        </div>

        {/* Category Breakdown Badges */}
        {costReport && (
          <div className="grid grid-cols-2 sm:grid-cols-5 gap-1.5 mt-3 pt-3 border-t border-slate-800 text-[10px] font-mono">
            <div className="p-1.5 rounded bg-slate-900/60 border border-slate-800">
              <span className="text-slate-400 flex items-center gap-1">
                <Server className="w-2.5 h-2.5 text-blue-400" /> Compute
              </span>
              <p className="font-bold text-slate-200 mt-0.5">${costReport.compute_total_usd}</p>
            </div>
            <div className="p-1.5 rounded bg-slate-900/60 border border-slate-800">
              <span className="text-slate-400 flex items-center gap-1">
                <Database className="w-2.5 h-2.5 text-emerald-400" /> Database
              </span>
              <p className="font-bold text-slate-200 mt-0.5">${costReport.database_total_usd}</p>
            </div>
            <div className="p-1.5 rounded bg-slate-900/60 border border-slate-800">
              <span className="text-slate-400 flex items-center gap-1">
                <Layers className="w-2.5 h-2.5 text-amber-400" /> Cache
              </span>
              <p className="font-bold text-slate-200 mt-0.5">${costReport.cache_total_usd}</p>
            </div>
            <div className="p-1.5 rounded bg-slate-900/60 border border-slate-800">
              <span className="text-slate-400 flex items-center gap-1">
                <HardDrive className="w-2.5 h-2.5 text-teal-400" /> Storage
              </span>
              <p className="font-bold text-slate-200 mt-0.5">${costReport.storage_total_usd}</p>
            </div>
            <div className="p-1.5 rounded bg-slate-900/60 border border-slate-800">
              <span className="text-slate-400 flex items-center gap-1">
                <Globe className="w-2.5 h-2.5 text-purple-400" /> Egress
              </span>
              <p className="font-bold text-slate-200 mt-0.5">${costReport.egress_total_usd}</p>
            </div>
          </div>
        )}
      </div>

      {/* ── Multi-Cloud Provider Switcher ─────────────────────────────────── */}
      <div className="flex items-center gap-1.5 bg-[#111726] border border-slate-800 p-1 rounded-xl">
        {(['aws', 'gcp', 'azure', 'self_hosted'] as CloudProvider[]).map((p) => {
          const comp = costReport?.provider_comparison?.[p]
          const price = comp ? `$${Math.round(comp.monthly_total_usd)}` : ''
          const label =
            p === 'aws'
              ? 'AWS'
              : p === 'gcp'
              ? 'Google Cloud'
              : p === 'azure'
              ? 'Azure'
              : 'Self-Hosted Bare Metal'
          return (
            <button
              key={p}
              onClick={() => setSelectedProvider(p)}
              className={`flex-1 py-1.5 px-2 rounded-lg text-xs font-mono font-medium transition-all text-center flex flex-col items-center ${
                selectedProvider === p
                  ? 'bg-indigo-600 text-white shadow-md'
                  : 'text-slate-400 hover:text-white hover:bg-slate-800/60'
              }`}
            >
              <span>{label}</span>
              {price && <span className="text-[10px] opacity-80">{price}</span>}
            </button>
          )
        })}
      </div>

      {/* ── Serverless vs Provisioned Comparison Card ─────────────────────── */}
      {costReport && costReport.serverless_monthly_total_usd > 0 && (
        <div className="p-3 rounded-xl bg-slate-900/90 border border-slate-800 flex items-center justify-between text-xs">
          <div className="flex items-center gap-2">
            <TrendingDown className="w-4 h-4 text-emerald-400" />
            <div>
              <p className="font-semibold text-white">Serverless Alternative</p>
              <p className="text-[10px] text-slate-400">Cloud Run / Lambda pay-per-request estimate</p>
            </div>
          </div>
          <div className="text-right font-mono">
            <span className="font-bold text-emerald-400 text-sm">
              ${Math.round(costReport.serverless_monthly_total_usd)}/mo
            </span>
            <p className="text-[9px] text-slate-500">
              {costReport.serverless_monthly_total_usd < costReport.monthly_total_usd
                ? `Save ~$${Math.round(costReport.monthly_total_usd - costReport.serverless_monthly_total_usd)}/mo`
                : 'Provisioned is cheaper at this volume'}
            </p>
          </div>
        </div>
      )}

      {/* ── Workload Sliders & Analytical Queueing Metrics ─────────────────── */}
      <div className="p-3.5 rounded-xl bg-[#111726]/80 border border-slate-800">
        <div className="flex items-center justify-between mb-2">
          <div className="flex items-center gap-1.5">
            <Sliders className="w-3.5 h-3.5 text-indigo-400" />
            <span className="text-xs font-mono font-bold text-slate-300 uppercase tracking-wide">
              Workload Mathematical Parameters
            </span>
          </div>
          <button
            onClick={() => setShowSliders((s) => !s)}
            className="text-[10px] font-mono text-indigo-400 hover:text-indigo-300 underline"
          >
            {showSliders ? 'Collapse Parameters' : 'Adjust Parameters'}
          </button>
        </div>

        {/* Collapsible Sliders */}
        {showSliders && (
          <div className="space-y-3 my-3 p-3 rounded-lg bg-slate-900/60 border border-slate-800/80 text-xs font-mono">
            <div>
              <div className="flex justify-between text-[11px] mb-1">
                <span className="text-slate-400">Registered Users</span>
                <span className="text-indigo-400 font-bold">{registeredUsers.toLocaleString()}</span>
              </div>
              <input
                type="range"
                min="5000"
                max="2000000"
                step="5000"
                value={registeredUsers}
                onChange={(e) => setRegisteredUsers(Number(e.target.value))}
                className="w-full accent-indigo-500"
              />
            </div>

            <div>
              <div className="flex justify-between text-[11px] mb-1">
                <span className="text-slate-400">Read / Write Ratio</span>
                <span className="text-indigo-400 font-bold">
                  {Math.round(readRatio * 100)}% Read · {Math.round((1 - readRatio) * 100)}% Write
                </span>
              </div>
              <input
                type="range"
                min="0.5"
                max="0.98"
                step="0.02"
                value={readRatio}
                onChange={(e) => setReadRatio(Number(e.target.value))}
                className="w-full accent-indigo-500"
              />
            </div>

            <div>
              <div className="flex justify-between text-[11px] mb-1">
                <span className="text-slate-400">Cache Hit Rate</span>
                <span className="text-indigo-400 font-bold">{Math.round(cacheHitRate * 100)}%</span>
              </div>
              <input
                type="range"
                min="0.5"
                max="0.99"
                step="0.01"
                value={cacheHitRate}
                onChange={(e) => setCacheHitRate(Number(e.target.value))}
                className="w-full accent-indigo-500"
              />
            </div>
          </div>
        )}

        {/* Analytical Workload Grid */}
        <div className="grid grid-cols-3 gap-2 text-[10px] font-mono mt-2">
          <div className="p-2 rounded bg-slate-900/80 border border-slate-800/60">
            <span className="text-slate-500">Peak RPS</span>
            <p className="font-bold text-white text-xs mt-0.5">{localMetrics.peakRps} req/s</p>
          </div>
          <div className="p-2 rounded bg-slate-900/80 border border-slate-800/60">
            <span className="text-slate-500">DB Read RPS</span>
            <p className="font-bold text-emerald-400 text-xs mt-0.5">{localMetrics.dbReadRps} req/s</p>
          </div>
          <div className="p-2 rounded bg-slate-900/80 border border-slate-800/60">
            <span className="text-slate-500">Working Set RAM</span>
            <p className="font-bold text-amber-400 text-xs mt-0.5">{localMetrics.workingSetGb} GB</p>
          </div>
        </div>
      </div>

      {/* ── FinOps Actionable Recommendations ─────────────────────────────── */}
      {costReport && costReport.finops_recommendations.length > 0 && (
        <div className="p-3.5 rounded-xl bg-indigo-950/30 border border-indigo-500/30 space-y-2">
          <div className="flex items-center gap-1.5 text-xs font-semibold text-indigo-300">
            <Sparkles className="w-3.5 h-3.5 text-indigo-400" />
            FinOps Optimization Suggestions
          </div>
          <div className="space-y-1.5">
            {costReport.finops_recommendations.map((rec, idx) => (
              <div
                key={idx}
                className="p-2 rounded-lg bg-slate-900/80 border border-indigo-900/40 text-[11px] text-slate-300 flex items-start gap-2"
              >
                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400 mt-0.5 flex-shrink-0" />
                <span className="leading-snug">{rec}</span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* ── Granular Component Cost Items ─────────────────────────────────── */}
      <div>
        <p className="text-xs font-mono font-bold text-slate-400 uppercase tracking-wide mb-2">
          Component Resource Cost Breakdown ({canvasNodes.length})
        </p>

        <div className="space-y-1.5">
          {canvasNodes.map((node) => {
            const item = costReport?.items.find((i) => i.component_id === node.id)
            const itemCost = item ? item.monthly_total_usd : (node.replicas || 1) * 60
            const vcpu = item ? item.vcpu_per_replica : 4
            const ram = item ? item.ram_gb_per_replica : 8

            return (
              <div
                key={node.id}
                className="p-2.5 rounded-xl bg-[#111726]/80 border border-slate-800 flex items-center justify-between text-xs"
              >
                <div>
                  <div className="flex items-center gap-1.5">
                    <span className="font-semibold text-white">{node.label || node.slug}</span>
                    <span className="text-[9px] font-mono px-1.5 py-0.2 rounded bg-slate-800 text-slate-400">
                      ×{node.replicas || 1}
                    </span>
                  </div>
                  <p className="text-[10px] font-mono text-slate-500 mt-0.5">
                    {node.category} · {vcpu} vCPU / {ram} GB RAM per node
                  </p>
                </div>
                <div className="font-mono text-right">
                  <span className="font-bold text-slate-200">${Math.round(itemCost)}</span>
                  <span className="text-[10px] text-slate-500 ml-1">/mo</span>
                </div>
              </div>
            )
          })}
        </div>
      </div>
    </div>
  )
}
