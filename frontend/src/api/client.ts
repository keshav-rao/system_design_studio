// Thin API client – all fetch calls live here so components stay clean.

const BASE = (import.meta.env.VITE_API_BASE_URL || '/api/v1').replace(/\/+$/, '')
const DEMO_SESSION_KEY = 'sds-demo-session-token'
let fallbackSessionToken: string | null = null

function createRandomToken(): string {
  const bytes = new Uint8Array(24)
  globalThis.crypto.getRandomValues(bytes)
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('')
}

export function getDemoSessionToken(): string {
  try {
    if (typeof localStorage !== 'undefined') {
      const existing = localStorage.getItem(DEMO_SESSION_KEY)
      if (existing && existing.length >= 32) return existing
      const created = createRandomToken()
      localStorage.setItem(DEMO_SESSION_KEY, created)
      return created
    }
  } catch {
    // Ignore storage access errors and keep an in-memory per-tab token.
  }
  fallbackSessionToken ??= createRandomToken()
  return fallbackSessionToken
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      'X-Demo-Session': getDemoSessionToken(),
      ...options?.headers,
    },
  })
  if (!res.ok) {
    const text = await res.text()
    throw new Error(`API ${res.status}: ${text}`)
  }
  return res.json() as Promise<T>
}

// ── Projects ────────────────────────────────────────────────────────────────

import type {
  CanvasResponse,
  CanvasSave,
  CanvasSaved,
  ProjectCreate,
  ProjectResponse,
  InterviewRequest,
  InterviewResponse,
  PlanRequest,
  RedesignRequest,
  DesignVersionResponse,
  ArchitecturePatchRequest,
  PatchResultResponse,
  WorkloadInput,
  ArchitectureCapacityReport,
  ArchitectureCostReport,
  CloudProvider,
  AdvisorAskRequest,
  AdvisorAskResponse,
  AdvisorMemoryResponse,
} from '../types/api'
import type { CostReport } from '../cost/model'
import type { ComponentItem, ComponentListResponse } from '../types/catalog'

export const api = {
  // Infrastructure cost
  estimateCost: (body: string) => request<CostReport>('/cost/estimate', { method: 'POST', body }),

  // Architecture validation
  validateDesign: (body: unknown) =>
    request<{ total_issues: number; errors: number; warnings: number }>('/validator/validate', {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  // Catalog
  getComponents: (limit = 150) =>
    request<ComponentListResponse>(`/catalog/components?limit=${limit}`),

  // Projects
  createProject: (body: ProjectCreate) =>
    request<ProjectResponse>('/projects', {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  listProjects: () => request<ProjectResponse[]>('/projects'),

  getProject: (id: string) => request<ProjectResponse>(`/projects/${id}`),

  listAllProjects: async () => {
    const all: ProjectResponse[] = []
    for (let offset = 0; ; offset += 200) {
      const page = await request<ProjectResponse[]>(`/projects?limit=200&offset=${offset}`)
      all.push(...page)
      if (page.length < 200) return all
    }
  },

  deleteProject: (id: string) => request<{ deleted: string }>(`/projects/${id}`, { method: 'DELETE' }),

  // Saved canvases
  createCanvas: (body: CanvasSave) =>
    request<CanvasSaved>('/projects/canvases', { method: 'POST', body: JSON.stringify(body) }),

  saveCanvas: (projectId: string, body: CanvasSave) =>
    request<CanvasSaved>(`/projects/${projectId}/canvas`, { method: 'PUT', body: JSON.stringify(body) }),

  getCanvas: (projectId: string) => request<CanvasResponse>(`/projects/${projectId}/canvas`),

  // Interview
  interview: (body: InterviewRequest) =>
    request<InterviewResponse>('/projects/interview', {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  discover: (body: InterviewRequest) =>
    request<InterviewResponse>('/projects/discovery', {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  // Plan generation
  generatePlan: (projectId: string, body: PlanRequest) =>
    request<DesignVersionResponse>(`/projects/${projectId}/plan`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  redesign: (projectId: string, body: RedesignRequest) =>
    request<DesignVersionResponse>(`/projects/${projectId}/redesign`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  // Design versions
  listDesigns: (projectId: string) =>
    request<DesignVersionResponse[]>(`/projects/${projectId}/designs`),

  getLatestDesign: (projectId: string) =>
    request<DesignVersionResponse>(`/projects/${projectId}/designs/latest`),

  // Compatibility check
  checkCompatibility: (sourceSlug: string, targetSlug: string) =>
    request<any>(`/catalog/compatibility/check`, {
      method: 'POST',
      body: JSON.stringify({ source_slug: sourceSlug, target_slug: targetSlug }),
    }),

  // Incremental Patch Engine
  patchArchitecture: (projectId: string, body: ArchitecturePatchRequest) =>
    request<PatchResultResponse>(`/projects/${projectId}/patch`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  // Workload Capacity Simulation
  getCapacity: (projectId: string, workload?: WorkloadInput) =>
    request<ArchitectureCapacityReport>(`/projects/${projectId}/capacity`, {
      method: 'POST',
      body: JSON.stringify(workload ?? {}),
    }),

  // Multi-Cloud Resource Pricing & FinOps
  getCostReport: (
    projectId: string,
    req?: { workload?: WorkloadInput; provider?: CloudProvider }
  ) =>
    request<ArchitectureCostReport>(`/projects/${projectId}/cost`, {
      method: 'POST',
      body: JSON.stringify(req ?? {}),
    }),

  // Context-aware RAG Advisor & Project Memory
  askAdvisor: (projectId: string, body: AdvisorAskRequest) =>
    request<AdvisorAskResponse>(`/projects/${projectId}/ask`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  getProjectMemory: (projectId: string) =>
    request<AdvisorMemoryResponse>(`/projects/${projectId}/memory`),

  clearProjectMemory: (projectId: string) =>
    request<{ deleted: number }>(`/projects/${projectId}/memory`, { method: 'DELETE' }),
}

export type { ComponentItem }
