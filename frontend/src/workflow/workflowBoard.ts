// Builds editable React Flow board frames for App Logic Workflows so every step
// and decision diamond can be dragged, inspected, edited, added, or deleted on /canvas.
import type { Board, BoardBox, BoardFrame, BoardLink } from '../schema/board.ts'
import type { SchemaModel } from '../schema/schemaModel.ts'
import { SHEET_WHY } from '../schema/why.ts'
import type { WorkflowFlow, WorkflowModel } from './workflowModel.ts'
import { layoutWorkflow, workflowBoxSvg } from './workflowSvg.ts'

const PAD = 40
const HEAD = 104
const FRAME_GAP = 100

export const workflowFrameId = (flowId: string) => `frame:workflow:${flowId}`

export async function buildWorkflowBoard(model: WorkflowModel, schema: SchemaModel): Promise<Board> {
  const hidden = new Set(schema.board?.hidden ?? [])
  const visibleFlows = model.flows.filter(f => f.nodes.length > 0 && !hidden.has(workflowFrameId(f.id)))
  if (!visibleFlows.length || hidden.has('frame:workflow')) {
    return { frames: [], boxes: [], links: [], width: 0, height: 0 }
  }

  const frames: BoardFrame[] = []
  const boxes: BoardBox[] = []
  const links: BoardLink[] = []
  let offsetX = 0
  let maxHeight = 0

  for (const flow of visibleFlows) {
    const built = await buildSingleFlowFrame(flow, schema, offsetX)
    if (!built) continue
    frames.push(built.frame)
    boxes.push(...built.boxes)
    links.push(...built.links)
    offsetX += built.frame.width + FRAME_GAP
    maxHeight = Math.max(maxHeight, built.frame.height)
  }

  return {
    frames,
    boxes,
    links,
    width: Math.max(0, offsetX - FRAME_GAP),
    height: maxHeight,
  }
}

async function buildSingleFlowFrame(
  flow: WorkflowFlow,
  schema: SchemaModel,
  frameX: number,
): Promise<{ frame: BoardFrame; boxes: BoardBox[]; links: BoardLink[] } | null> {
  const layout = await layoutWorkflow(flow)
  if (!layout.boxes.length) return null

  const frameId = workflowFrameId(flow.id)
  const shiftX = PAD - 44
  const shiftY = HEAD - 76

  const boxes: BoardBox[] = layout.boxes.map(b => ({
    id: b.node.id,
    frame: frameId,
    label: b.node.label.replace(/\n/g, ' '),
    x: b.x + shiftX,
    y: b.y + shiftY,
    width: b.width,
    height: b.height,
    svg: workflowBoxSvg({ x: 0, y: 0, width: b.width, height: b.height }, b.node),
  }))

  const links: BoardLink[] = layout.edges
    .filter(e => e.points.length >= 2)
    .map(e => ({
      id: e.id,
      from: e.source,
      to: e.target,
      // linksSvg renders in board-space, so offset by frameX
      points: e.points.map(p => ({ x: p.x + shiftX + frameX, y: p.y + shiftY })),
      color: '#374151',
      dash: e.edge.style === 'dashed' ? '5 3' : '',
      markerEnd: 'url(#wf-arrow)',
      ...(e.edge.label ? { label: e.edge.label } : {}),
    }))

  const custom = schema.board?.frames[frameId]
  const width = Math.max(760, layout.width + PAD * 2 - 88)
  const height = Math.max(280, layout.height + HEAD - 76 + PAD)

  const frame: BoardFrame = {
    id: frameId,
    sheet: 'workflow',
    title: custom?.title ?? `App workflow: ${flow.title}`,
    why: custom?.why ?? (flow.description || SHEET_WHY.workflow.why),
    x: frameX,
    y: 0,
    width,
    height,
  }
  return { frame, boxes, links }
}
