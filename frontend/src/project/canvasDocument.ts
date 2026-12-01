// What a canvas is when saved, and whether it has unsaved changes. No React here.
import type { Edge } from '@xyflow/react'
import type { SketchNode } from '../diagram/canvas.tsx'
import { cleanSettings, type CostSettings } from '../cost/model.ts'
import { cleanEdits, type Edits } from '../schema/edits.ts'

/** How the reader arranged the schema boxes; they themselves are derived from the architecture. */
export type BoardView = { moved?: Record<string, { x: number; y: number }>; hidden?: boolean; brief?: string; edits?: Edits; cost?: CostSettings }

export type Diagram = {
  name: string; nodes: SketchNode[]; edges: Edge[]; updated: string
  /** Identifies this editing session, so a late save cannot mark another canvas as saved. */
  key?: string
  view?: BoardView
  projectId?: string
  /** Revision last loaded or saved; absent until the first save. */
  revision?: number
  designVersion?: number
  /** Fingerprint of the content last loaded or saved. */
  baseline?: string
}

export const blankDiagram = (): Diagram => ({ name: 'Untitled architecture', nodes: [], edges: [], updated: new Date().toISOString(), key: crypto.randomUUID() })

/** Only what a person can change; selection and measurements are not edits. */
export function fingerprint(d: Pick<Diagram, 'name' | 'nodes' | 'edges' | 'view'>): string {
  const text = JSON.stringify([
    d.name,
    d.nodes.map(n => [n.id, Math.round(n.position.x), Math.round(n.position.y), n.data.label, n.data.slug, n.data.category, n.data.description ?? '', n.data.config ?? null]),
    d.edges.map(e => [e.id, e.source, e.target, e.label ?? '']),
    // Added only when used, so canvases saved before the boxes existed do not look edited.
    ...(d.view?.hidden || Object.keys(d.view?.moved ?? {}).length ? [[Boolean(d.view?.hidden), Object.entries(d.view?.moved ?? {}).sort(([a], [b]) => (a < b ? -1 : 1))]] : []),
    ...(Object.keys(d.view?.edits ?? {}).length ? [Object.entries(d.view?.edits ?? {}).sort(([a], [b]) => (a < b ? -1 : 1))] : []),
    // What the design itself says is not an edit; the reader's own choices are.
    ...(view => { const { users: _, availability: __, ...chosen } = view ?? {}; return Object.keys(chosen).length ? [JSON.stringify(Object.entries(chosen).sort(([a], [b]) => (a < b ? -1 : 1)))] : [] })(d.view?.cost),
  ])
  // Two independent 32-bit hashes: compact, and collisions are not a practical concern.
  let a = 0x811c9dc5
  let b = 5381
  for (let i = 0; i < text.length; i++) {
    const c = text.charCodeAt(i)
    a = Math.imul(a ^ c, 0x01000193)
    b = (Math.imul(b, 33) + c) | 0
  }
  return `${text.length}-${(a >>> 0).toString(36)}-${(b >>> 0).toString(36)}`
}

export const hasUnsavedChanges = (d: Diagram) =>
  d.baseline === undefined ? d.nodes.length > 0 : fingerprint(d) !== d.baseline

export function toDocument(d: Pick<Diagram, 'nodes' | 'edges' | 'view'>): { nodes: SketchNode[]; edges: Edge[]; view?: BoardView } {
  return {
    nodes: d.nodes.map(({ id, type, position, data }) => ({ id, type, position, data })),
    edges: d.edges.map(({ selected: _, ...edge }) => edge),
    ...(d.view ? { view: d.view } : {}),
  }
}

/** Refuses anything that would crash the editor. */
export function fromDocument(doc: unknown): { nodes: SketchNode[]; edges: Edge[]; view: BoardView } {
  const { nodes, edges, view } = (doc ?? {}) as { nodes?: unknown; edges?: unknown; view?: BoardView | null }
  const ok = Array.isArray(nodes) && Array.isArray(edges)
    && nodes.every(n => typeof n?.id === 'string' && Number.isFinite(n?.position?.x) && Number.isFinite(n?.position?.y) && typeof n?.data?.label === 'string' && typeof n?.data?.slug === 'string')
    && edges.every(e => typeof e?.id === 'string' && typeof e?.source === 'string' && typeof e?.target === 'string')
  if (!ok) throw new Error('This file is not a valid canvas')
  const moved = Object.fromEntries(Object.entries(view?.moved && typeof view.moved === 'object' ? view.moved : {})
    .filter(([, p]) => Number.isFinite(p?.x) && Number.isFinite(p?.y)).map(([id, p]) => [id, { x: p.x, y: p.y }]))
  const edits = cleanEdits(view?.edits)
  const cost = cleanSettings(view?.cost)
  return {
    nodes: nodes as SketchNode[], edges: edges as Edge[],
    view: { ...(Object.keys(moved).length ? { moved } : {}), ...(Object.keys(edits).length ? { edits } : {}), ...(Object.keys(cost).length ? { cost } : {}), ...(view?.hidden === true ? { hidden: true } : {}), ...(typeof view?.brief === 'string' ? { brief: view.brief.slice(0, 20000) } : {}) },
  }
}
