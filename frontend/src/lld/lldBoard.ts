// Builds an editable React Flow board frame for the Low-Level Design (UML) diagram
// placed above the High-Level Design on /canvas.
import type { Board, BoardBox, BoardFrame, BoardLink } from '../schema/board.ts'
import type { SchemaModel } from '../schema/schemaModel.ts'
import { SHEET_WHY } from '../schema/why.ts'
import type { LldModel } from './lldModel.ts'
import { layoutLld, lldBoxSvg } from './lldSvg.ts'

const PAD = 36
const HEAD = 104

export async function buildLldBoard(lld: LldModel, schema: SchemaModel): Promise<Board> {
  if (schema.board?.hidden.includes('frame:lld') || !lld.classes.length) {
    return { frames: [], boxes: [], links: [], width: 0, height: 0 }
  }
  const layout = await layoutLld(lld)
  if (!layout.boxes.length) {
    return { frames: [], boxes: [], links: [], width: 0, height: 0 }
  }

  // layoutLld uses dx=36, dy=48; re-anchor inside frame:lld below header.
  const shiftX = PAD - 36
  const shiftY = HEAD - 48
  const boxes: BoardBox[] = layout.boxes.map(b => ({
    id: b.cls.id,
    frame: 'frame:lld',
    label: b.cls.name,
    x: b.x + shiftX,
    y: b.y + shiftY,
    width: b.width,
    height: b.height,
    svg: lldBoxSvg({ x: 0, y: 0, width: b.width, height: b.height }, b.cls),
  }))

  const links: BoardLink[] = layout.edges
    .filter(e => e.points.length >= 2)
    .map(e => {
      const kind = e.relation.kind
      const color =
        kind === 'implements' ? '#2563eb' : kind === 'composition' ? '#0f766e' : '#475569'
      return {
        id: e.id,
        from: e.source,
        to: e.target,
        points: e.points.map(p => ({ x: p.x + shiftX, y: p.y + shiftY })),
        color,
        dash: kind === 'implements' ? '5 3' : '',
        markerEnd: kind === 'implements' || kind === 'extends' ? 'url(#lld-implements)' : 'url(#lld-assoc)',
        ...(kind === 'composition' ? { markerStart: 'url(#lld-comp-start)' } : {}),
        ...(e.relation.label ? { label: e.relation.label } : {}),
      }
    })

  const frameMeta = schema.board?.frames['frame:lld'] ?? SHEET_WHY.lld
  const width = Math.max(760, layout.width + PAD * 2 - 72)
  const height = Math.max(240, layout.height + HEAD - 48 + PAD)
  const frame: BoardFrame = {
    id: 'frame:lld',
    sheet: 'lld',
    title: frameMeta.title,
    why: frameMeta.why,
    x: 0,
    y: 0,
    width,
    height,
  }
  return { frames: [frame], boxes, links, width, height }
}
