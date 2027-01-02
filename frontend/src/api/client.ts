// Thin API client – all fetch calls live here so components stay clean.

const BASE = (import.meta.env.VITE_API_BASE_URL || '/api/v1').replace(/\/+$/, '')
const DEMO_SESSION_KEY = 'sds-demo-session-token'
const AUTH_TOKEN_KEY = 'sds-auth-token'
let fallbackSessionToken: string | null = null
let fallbackAuthToken: string | null = null

export function getAuthToken(): string | null {
  try {
    if (typeof window !== 'undefined' && window.location.hash.includes('auth_token=')) {
      const hash = new URLSearchParams(window.location.hash.slice(1))
      const tok = hash.get('auth_token')
      if (tok) {
        setAuthToken(tok)
        window.history.replaceState(null, '', window.location.pathname + window.location.search)
        return tok
      }
    }
    if (typeof localStorage !== 'undefined') {
      return localStorage.getItem(AUTH_TOKEN_KEY)
    }
  } catch {
    // Ignore storage errors
  }
  return fallbackAuthToken
}

export function setAuthToken(token: string | null): void {
  fallbackAuthToken = token
  try {
    if (typeof localStorage !== 'undefined') {
      if (token) localStorage.setItem(AUTH_TOKEN_KEY, token)
      else localStorage.removeItem(AUTH_TOKEN_KEY)
    }
  } catch {
    // Ignore storage errors
  }
}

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

function formatApiError(statusCode: number, text: string): string {
  try {
    const parsed = JSON.parse(text) as {
      detail?: unknown
      error?: { message?: string; remediation?: string }
    }
    if (parsed?.error?.message) {
      const rem = parsed.error.remediation ? ` ${parsed.error.remediation}` : ''
      return `API ${statusCode}: ${parsed.error.message}${rem}`
    }
    if (typeof parsed?.detail === 'string') {
      return `API ${statusCode}: ${parsed.detail}`
    }
  } catch {
    // Fall back to raw text
  }
  return `API ${statusCode}: ${text}`
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const authToken = getAuthToken()
  const res = await fetch(`${BASE}${path}`, {
    credentials: 'include',
    ...options,
    headers: {
      'Content-Type': 'application/json',
      'X-Demo-Session': getDemoSessionToken(),
      ...(authToken ? { Authorization: `Bearer ${authToken}` } : {}),
      ...options?.headers,
    },
  })
  if (!res.ok) {
    const text = await res.text()
    throw new Error(formatApiError(res.status, text))
  }
  return res.json() as Promise<T>
}

// ── Projects ────────────────────────────────────────────────────────────────

import type {
  AuthProvidersResponse,
  AuthSessionResponse,
  CanvasResponse,
  CanvasSave,
  CanvasSaved,
  LoginRequest,
  MagicLinkRequestResponse,
  ProjectCreate,
  ProjectResponse,
  ProjectShareResponse,
  ProjectUpdate,
  SignupRequest,
  InterviewRequest,
  InterviewResponse,
  PlanRequest,
  RedesignRequest,
  DesignVersionResponse,
  ArchitecturePatchRequest,
  PatchResultResponse,
  UserResponse,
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
  // Authentication & identity
  getAuthProviders: () => request<AuthProvidersResponse>('/auth/providers'),
  getMe: () => request<UserResponse>('/auth/me'),
  setUsername: (username: string) =>
    request<UserResponse>('/auth/username', {
      method: 'POST',
      body: JSON.stringify({ username }),
    }),
  signup: async (body: SignupRequest) => {
    const session = await request<AuthSessionResponse>('/auth/signup', {
      method: 'POST',
      body: JSON.stringify(body),
    })
    setAuthToken(session.access_token)
    return session
  },
  login: async (body: LoginRequest) => {
    const session = await request<AuthSessionResponse>('/auth/login', {
      method: 'POST',
      body: JSON.stringify(body),
    })
    setAuthToken(session.access_token)
    return session
  },
  devLogin: async () => {
    const session = await request<AuthSessionResponse>('/auth/dev-login', { method: 'POST' })
    setAuthToken(session.access_token)
    return session
  },
  requestMagicLink: (identifier: string) =>
    request<MagicLinkRequestResponse>('/auth/magic-link/request', {
      method: 'POST',
      body: JSON.stringify({ identifier }),
    }),
  verifyMagicLink: async (token: string) => {
    const session = await request<AuthSessionResponse>('/auth/magic-link/verify', {
      method: 'POST',
      body: JSON.stringify({ token }),
    })
    setAuthToken(session.access_token)
    return session
  },
  logout: async () => {
    await request<{ logged_out: boolean }>('/auth/logout', { method: 'POST' }).catch(() => undefined)
    setAuthToken(null)
  },
  oauthLoginUrl: (provider: 'google' | 'github') => `${BASE}/auth/oauth/${provider}/login`,

  // Project sharing
  listProjectShares: (projectId: string) =>
    request<ProjectShareResponse[]>(`/projects/${projectId}/shares`),
  shareProject: (projectId: string, identifier: string, role: 'viewer' | 'editor' = 'editor') =>
    request<ProjectShareResponse>(`/projects/${projectId}/shares`, {
      method: 'POST',
      body: JSON.stringify({ identifier, role }),
    }),
  revokeProjectShare: (projectId: string, userId: string) =>
    request<{ revoked: string }>(`/projects/${projectId}/shares/${userId}`, { method: 'DELETE' }),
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

  listPublicProjects: () => request<ProjectResponse[]>('/projects/public'),

  getProject: (id: string) => request<ProjectResponse>(`/projects/${id}`),

  updateProject: (id: string, body: ProjectUpdate) =>
    request<ProjectResponse>(`/projects/${id}`, {
      method: 'PATCH',
      body: JSON.stringify(body),
    }),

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
