// Keeps the schema boxes on the white board in step with the architecture, and editable.
import { ViewportPortal, type Edge, type Node, type NodeChange, type NodeProps } from '@xyflow/react'
import { memo, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { toDiagramEdge, toDiagramNode, type SketchNode } from '../diagram/canvas.tsx'
import { edgeText, nodeName } from '../diagram/model.ts'
import { buildLldBoard } from '../lld/lldBoard.ts'
import { buildLldModel } from '../lld/lldModel.ts'
import { LLD_DEFS } from '../lld/lldSvg.ts'
import { BOARD_DEFS, buildBoard, frameSvg, linksSvg, placeBoard, type Board, type Spot } from '../schema/board.ts'
import { applyEdits, applyLldEdits, chipOf, contentOf, lldContentOf, newContent, type AddKind, type Content, type Edits } from '../schema/edits.ts'
import { buildSchema, type SchemaModel } from '../schema/schemaModel.ts'
import { whyConnection } from '../schema/why.ts'
import type { CostReport, Currency } from '../cost/model.ts'
import type { BoardView } from './canvasDocument.ts'
import type { ConnectionRow } from './BoxEditor.tsx'
import '../agent/agent.css'

const PREFIX = 'board:'
export const isBoardId = (id: string) => id.startsWith(PREFIX)
type BoardNode = Node<{ svg: string; label: string; color: string; fixed?: boolean }>

const FrameNode = memo(({ data, width, height, selected }: NodeProps<BoardNode>) => <div className={`board-frame${selected ? ' is-selected' : ''}`}>
  <svg width={width} height={height} dangerouslySetInnerHTML={{ __html: data.svg }} /><div className="board-grip" title="Drag to move. Click to edit." />
</div>)
const BoxNode = memo(({ data, width, height, selected }: NodeProps<BoardNode>) =>
  <div className={`board-box${data.fixed ? ' fixed' : ''}${selected ? ' is-selected' : ''}`}><svg width={width} height={height} dangerouslySetInnerHTML={{ __html: data.svg }} /></div>)
export const boardNodeTypes = { boardFrame: FrameNode, boardBox: BoxNode }

const EMPTY: Board = { frames: [], boxes: [], links: [], width: 0, height: 0 }

export function useBoard(nodes: SketchNode[], edges: Edge[], name: string, view: BoardView, setView: (change: (v: BoardView) => BoardView) => void, layoutKey: unknown, notify: (m: string) => void, report: CostReport | null = null, currency?: Currency) {
  const [state, setState] = useState<{ board: Board; x: number; y: number }>({ board: EMPTY, x: 0, y: 0 })
  const [lldState, setLldState] = useState<{ board: Board; x: number; y: number }>({ board: EMPTY, x: 0, y: 0 })
  const [selected, setSelected] = useState<string[]>([])
  const [focus, setFocus] = useState('')
  const edits = useMemo(() => view.edits ?? {}, [view.edits])
  // Rebuild only when something is changed, not while something is dragged.
  const signature = useMemo(() => JSON.stringify([name, view.brief ?? '', nodes.map(n => [n.id, n.data.label, n.data.slug, n.data.category, n.data.layer, n.data.config, n.data.description]), edges.map(e => [e.id, e.source, e.target, e.label, e.data?.protocol])]), [nodes, edges, name, view.brief])
  const { models, links, schema, lld } = useMemo(() => {
    const models = nodes.map(n => ({ ...toDiagramNode(n), rationale: n.data.description }))
    const links = edges.map(toDiagramEdge)
    const base = buildSchema(models, links, { context: `${name} ${view.brief ?? ''}` })
    const nextSchema = applyEdits(base, edits, models) as SchemaModel
    const baseLld = buildLldModel(models, links, nextSchema, { context: `${name} ${view.brief ?? ''}` })
    return { models, links, schema: nextSchema, lld: applyLldEdits(baseLld, edits) }
  }, [signature, edits])
  const latest = useRef({ nodes, edits })
  latest.current = { nodes, edits }

  useEffect(() => {
    let live = true
    const timer = window.setTimeout(() => {
      Promise.all([
        buildBoard(models, links, schema, report && { report, currency }),
        buildLldBoard(lld, schema),
      ]).then(([board, lldBoard]) => {
        if (!live) return
        const place = latest.current.nodes
        const left = place.length ? Math.min(...place.map(n => n.position.x)) : 0
        const top = place.length ? Math.min(...place.map(n => n.position.y)) : 0
        const bottom = Math.max(0, ...place.map(n => n.position.y + (Number(n.data.size?.height) || n.measured?.height || 120)))
        setState({ board, x: left, y: bottom + 160 })
        setLldState({ board: lldBoard, x: left, y: top - Math.max(240, lldBoard.height) - 140 })
      }, () => {
        if (live) {
          setState(s => ({ ...s, board: EMPTY }))
          setLldState(s => ({ ...s, board: EMPTY }))
        }
      })
    }, 120)
    return () => { live = false; window.clearTimeout(timer) }
  }, [models, links, schema, lld, layoutKey, report, currency])

  // ---- changing boxes, with undo ----
  const history = useRef<Edits[]>([])
  const [canUndo, setCanUndo] = useState(false)
  useEffect(() => { history.current = []; setCanUndo(false); setSelected([]) }, [layoutKey])
  const typing = useRef({ id: '', at: 0 })
  const change = useCallback((patch: (e: Edits) => Edits, id = '') => {
    const before = latest.current.edits
    const next = patch(before)
    latest.current.edits = next
    // Continuous typing in one box is a single undo step.
    const now = Date.now()
    const same = id !== '' && typing.current.id === id && now - typing.current.at < 1500
    typing.current = { id, at: now }
    if (!same) history.current = [...history.current.slice(-49), before]
    setCanUndo(true)
    setView(v => ({ ...v, edits: next }))
  }, [setView])
  const undo = useCallback(() => {
    const last = history.current.pop()
    if (!last) return
    latest.current.edits = last
    setCanUndo(history.current.length > 0)
    setView(v => ({ ...v, edits: last }))
  }, [setView])
  const edit = (id: string, c: Content) => {
    // A last keystroke arriving after the box was deleted must not bring it back.
    const now = latest.current.edits
    if (now[id] === null || (id.startsWith('new:') && !(id in now))) return
    change(e => ({ ...e, [id]: c }), id)
  }
  const reset = (id: string) => change(({ [id]: _, ...rest }) => rest)
  const deleteBoxes = (ids: string[]) => {
    if (!ids.length) return
    change(e => ids.reduce((out, id) => {
      const chip = chipOf(id)
      if (chip) {
        // Deleting a sender or receiver changes the event it belongs to.
        const event = out[chip.event] ?? contentOf(chip.event, schema)
        return event && event.kind === 'event' ? { ...out, [chip.event]: { ...event, [chip.side]: event[chip.side].filter(n => n !== chip.node) } } : out
      }
      if (id.startsWith('new:')) { const { [id]: _, ...rest } = out; return rest }
      return { ...out, [id]: null }
    }, e))
    setSelected([])
    notify(`${ids.length > 1 ? `${ids.length} boxes` : 'Box'} deleted. Use Undo to bring ${ids.length > 1 ? 'them' : 'it'} back.`)
  }
  const add = (kind: AddKind): string | null => {
    const c = newContent(kind, models, schema)
    if (typeof c === 'string') { notify(c); return null }
    const id = `new:${crypto.randomUUID().slice(0, 8)}`
    // Adding to a sheet that was deleted brings the sheet back.
    const frame = { lld: 'frame:lld', table: 'frame:data', event: 'frame:events', api: 'frame:apis', store: 'frame:stores', note: 'frame:notes' }[kind]
    change(e => {
      const next = { ...e, [id]: c }
      if (next[frame] === null) delete next[frame]
      return next
    })
    setView(v => ({ ...v, hidden: undefined }))
    setSelected([id])
    setFocus('')
    return PREFIX + id
  }
  const deleted = Object.entries(edits).filter(([, c]) => c === null).length
  const restoreAll = () => change(e => Object.fromEntries(Object.entries(e).filter(([, c]) => c !== null)))

  const { board, x, y } = state
  const { board: lldBoard, x: lx, y: ly } = lldState
  const moved = useMemo(() => view.moved ?? {}, [view.moved])
  const placed = useMemo(() => placeBoard(board, moved), [board, moved])
  const placedLld = useMemo(() => placeBoard(lldBoard, moved), [lldBoard, moved])
  const shown = !view.hidden

  const toNodes = (src: ReturnType<typeof placeBoard>, ox: number, oy: number) => [
    ...src.frames.map(f => ({ id: PREFIX + f.id, type: 'boardFrame', position: { x: f.x + ox, y: f.y + oy }, data: { svg: frameSvg(f), label: f.title, color: '#e2e8f0' }, width: f.width, height: f.height, measured: { width: f.width, height: f.height }, dragHandle: '.board-grip', zIndex: -2, selected: selected.includes(f.id), style: { pointerEvents: 'none' as const } })),
    ...src.boxes.map(b => ({ id: PREFIX + b.id, type: 'boardBox', position: { x: b.x + ox, y: b.y + oy }, data: { svg: b.svg, label: b.label, color: '#94a3b8', fixed: b.fixed }, width: b.width, height: b.height, measured: { width: b.width, height: b.height }, draggable: !b.fixed, selectable: !b.fixed, deletable: !b.fixed, zIndex: b.fixed ? -1 : 0, selected: selected.includes(b.id), ...(b.fixed ? { style: { pointerEvents: 'none' as const } } : {}) })),
  ]

  const boardNodes = useMemo<BoardNode[]>(() => !shown ? [] : [
    ...toNodes(placedLld, lx, ly),
    ...toNodes(placed, x, y),
  ].map(n => ({ ...n, connectable: false })), [placedLld, placed, shown, lx, ly, x, y, selected])

  /** Moves are remembered: frames relative to the board, boxes relative to their frame. */
  const onBoardChange = (changes: NodeChange[]) => {
    const spots: Record<string, Spot> = {}
    const remove: string[] = []
    let pick: string[] | null = null
    for (const c of changes) {
      if (!('id' in c)) continue
      const id = c.id.slice(PREFIX.length)
      if (c.type === 'remove') remove.push(id)
      if (c.type === 'select') { const list: string[] = pick ?? selected; pick = c.selected ? [...new Set([...list, id])] : list.filter(k => k !== id) }
      if (c.type !== 'position' || !c.position) continue
      const inLld = id === 'frame:lld' || lldBoard.boxes.some(b => b.id === id)
      const box = (inLld ? lldBoard : board).boxes.find(b => b.id === id)
      const frame = (inLld ? placedLld : placed).frames.find(f => f.id === (box?.frame ?? id))
      const [ox, oy] = inLld ? [lx, ly] : [x, y]
      if (frame) spots[id] = { x: Math.round(c.position.x - ox - (box ? frame.x : 0)), y: Math.round(c.position.y - oy - (box ? frame.y : 0)) }
    }
    if (pick) setSelected(pick)
    if (remove.length) deleteBoxes(remove)
    if (Object.keys(spots).length) setView(v => ({ ...v, moved: { ...v.moved, ...spots } }))
  }

  const wires = useMemo(() => shown && placed.links.length ? BOARD_DEFS + linksSvg(placed.links) : '', [placed, shown])
  const lldWires = useMemo(() => shown && placedLld.links.length ? LLD_DEFS + linksSvg(placedLld.links) : '', [placedLld, shown])
  const overlay = (wires || lldWires) ? <ViewportPortal><svg width="1" height="1" style={{ position: 'absolute', left: 0, top: 0, overflow: 'visible', pointerEvents: 'none' }} dangerouslySetInnerHTML={{ __html: `${lldWires ? `<g transform="translate(${lx} ${ly})">${lldWires}</g>` : ''}${wires ? `<g transform="translate(${x} ${y})">${wires}</g>` : ''}` }} /></ViewportPortal> : null

  // ---- what the side panel edits ----
  const one = selected.length === 1 ? selected[0] : null
  const target = one ? chipOf(one)?.event ?? one : null
  const allFrames = [...lldBoard.frames, ...board.frames]
  const allBoxes = [...lldBoard.boxes, ...board.boxes]
  const frame = target ? allFrames.find(f => f.id === target) : undefined
  const content: Content | null = target ? (frame ? { kind: 'frame', title: frame.title, why: frame.why } : lldContentOf(target, lld) ?? contentOf(target, schema)) : null
  const numbers = target ? allBoxes.find(b => b.id === target)?.numbers : undefined
  const rows: ConnectionRow[] | undefined = numbers?.flatMap(n => {
    const e = links[n - 1]
    const [s, t] = [models.find(m => m.id === e?.source_id), models.find(m => m.id === e?.target_id)]
    return e && s && t ? [{ id: edges[n - 1].id, number: n, title: `${nodeName(s)} → ${nodeName(t)}`, carries: edgeText(e, s, t), why: whyConnection(e, s, t, schema) }] : []
  })
  const label = target ? (frame?.title ?? allBoxes.find(b => b.id === target)?.label ?? (content && 'name' in content ? content.name : content && 'title' in content ? content.title : 'New box')) : ''

  /** Where a box or sheet is on the canvas, so the view can go straight to it. */
  const rectOf = (id: string) => {
    const b = boardNodes.find(n => n.id === id)
    return b ? { x: b.position.x, y: b.position.y, width: b.width!, height: b.height! } : null
  }
  return {
    rectOf,
    boardNodes, onBoardChange, overlay, board, lldBoard, lld, moved, schema, models, add, undo, canUndo, deleted, restoreAll,
    panel: target && shown && (content || rows || frame || allBoxes.some(b => b.id === target)) ? { id: target, title: label, content, rows, focus, edited: target in edits && !target.startsWith('new:') } : null,
    edit, reset, deleteBox: () => deleteBoxes(one ? [one] : selected), setWhy: (id: string, text: string) => edit(`why:${id}`, { kind: 'why', text }),
    select: (id: string | null, text = '') => { setSelected(id ? [id.slice(PREFIX.length)] : []); setFocus(text ? `${text}\n${Date.now()}` : '') },
    frames: shown ? allFrames.map(f => ({ id: PREFIX + f.id, title: f.title })) : [],
  }
}
