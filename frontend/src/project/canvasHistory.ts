import type { Edge } from '@xyflow/react'
import type { SketchNode } from '../diagram/canvas.tsx'
import type { BoardView } from './canvasDocument.ts'

export type CanvasSnapshot = {
  name: string
  nodes: SketchNode[]
  edges: Edge[]
  view: BoardView
}

export type CanvasHistoryState = {
  past: CanvasSnapshot[]
  future: CanvasSnapshot[]
  lastGroupKey: string
  lastGroupAt: number
}

export const MAX_HISTORY = 60

export function createCanvasHistory(): CanvasHistoryState {
  return { past: [], future: [], lastGroupKey: '', lastGroupAt: 0 }
}

export function cloneCanvasSnapshot(s: CanvasSnapshot): CanvasSnapshot {
  return {
    name: s.name,
    nodes: s.nodes.map(n => ({
      id: n.id,
      type: n.type,
      position: { x: n.position.x, y: n.position.y },
      data: structuredClone(n.data),
    })) as SketchNode[],
    edges: s.edges.map(({ selected: _, ...e }) => ({
      ...e,
      ...(e.data ? { data: structuredClone(e.data) } : {}),
      ...(e.style ? { style: { ...e.style } } : {}),
    })) as Edge[],
    view: structuredClone(s.view),
  }
}

export function pushCanvasHistory(
  state: CanvasHistoryState,
  before: CanvasSnapshot,
  groupKey = '',
  now = Date.now(),
  coalesceMs = 1500,
): CanvasHistoryState {
  const coalesced =
    groupKey !== '' &&
    state.lastGroupKey === groupKey &&
    now - state.lastGroupAt < coalesceMs
  return {
    past: coalesced
      ? state.past
      : [...state.past.slice(-(MAX_HISTORY - 1)), cloneCanvasSnapshot(before)],
    future: [],
    lastGroupKey: groupKey,
    lastGroupAt: now,
  }
}

export function stepUndo(
  state: CanvasHistoryState,
  current: CanvasSnapshot,
): { history: CanvasHistoryState; snapshot: CanvasSnapshot | null } {
  if (!state.past.length) return { history: state, snapshot: null }
  const snapshot = cloneCanvasSnapshot(state.past[state.past.length - 1])
  return {
    snapshot,
    history: {
      past: state.past.slice(0, -1),
      future: [...state.future, cloneCanvasSnapshot(current)],
      lastGroupKey: '',
      lastGroupAt: 0,
    },
  }
}

export function stepRedo(
  state: CanvasHistoryState,
  current: CanvasSnapshot,
): { history: CanvasHistoryState; snapshot: CanvasSnapshot | null } {
  if (!state.future.length) return { history: state, snapshot: null }
  const snapshot = cloneCanvasSnapshot(state.future[state.future.length - 1])
  return {
    snapshot,
    history: {
      past: [...state.past, cloneCanvasSnapshot(current)],
      future: state.future.slice(0, -1),
      lastGroupKey: '',
      lastGroupAt: 0,
    },
  }
}
