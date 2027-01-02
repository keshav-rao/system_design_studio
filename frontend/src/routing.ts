export type AppPage =
  | 'home'
  | 'login'
  | 'signup'
  | 'library'
  | 'projects'
  | 'discover'
  | 'questions'
  | 'results'
  | 'canvas'

export type ParsedRoute = {
  page: AppPage
  projectId: string | null
  projectSlug: string | null
  appSlug: string | null
}

const UUID_RE = '[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}'
const PROJECT_ROUTE_RE = new RegExp(`^/([^/]+)/([^/]+?)-(${UUID_RE})-(questions|result|canvas)/?$`, 'i')
const FALLBACK_PROJECT_ROUTE_RE = /^\/([^/]+)\/([^/]+?)-([a-z0-9]+)-(questions|result|canvas)\/?$/i

export function slugifySegment(value: string | null | undefined, fallback: string): string {
  const cleaned = (value ?? '')
    .toLowerCase()
    .trim()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 48)
  return cleaned || fallback
}

export function buildProjectRoute(
  kind: 'questions' | 'result' | 'canvas',
  project: { id: string; name?: string | null; app_name?: string | null },
): string {
  const projectSlug = slugifySegment(project.name, 'project')
  const appSlug = slugifySegment(project.app_name || project.name, 'app')
  return `/${projectSlug}/${appSlug}-${project.id}-${kind}`
}

export function parseRoute(pathname: string): ParsedRoute {
  const normalized = pathname || '/'
  if (normalized === '/' || normalized === '') {
    return { page: 'home', projectId: null, projectSlug: null, appSlug: null }
  }

  const projectMatch = normalized.match(PROJECT_ROUTE_RE) ?? normalized.match(FALLBACK_PROJECT_ROUTE_RE)
  if (projectMatch) {
    const [, projectSlug, appSlug, projectId, kind] = projectMatch
    const page: AppPage = kind === 'result' ? 'results' : (kind as 'questions' | 'canvas')
    return { page, projectId, projectSlug, appSlug }
  }

  const parts = normalized.split('/').filter(Boolean)
  const first = (parts[0] ?? '').toLowerCase()

  if (first === 'login') return { page: 'login', projectId: null, projectSlug: null, appSlug: null }
  if (first === 'signup') return { page: 'signup', projectId: null, projectSlug: null, appSlug: null }
  if (first === 'library') return { page: 'library', projectId: null, projectSlug: null, appSlug: null }
  if (first === 'projects') return { page: 'projects', projectId: null, projectSlug: null, appSlug: null }
  if (first === 'discover') return { page: 'discover', projectId: null, projectSlug: null, appSlug: null }
  if (first === 'canvas') return { page: 'canvas', projectId: parts[1] ?? null, projectSlug: null, appSlug: null }
  if (first === 'results' || first === 'result') {
    return { page: 'results', projectId: parts[1] ?? null, projectSlug: null, appSlug: null }
  }
  if (first === 'questions') {
    return { page: 'questions', projectId: parts[1] ?? null, projectSlug: null, appSlug: null }
  }
  return { page: 'home', projectId: null, projectSlug: null, appSlug: null }
}
