// The imported shape library: one SVG file per shape under public/shapes.
import type { DiagramNode } from './model.ts'

export interface LibraryShape { slug: string; name: string; library: string; width: number; height: number }

const SLUG = /^shape:([a-z0-9-]+\/[a-z0-9-]+)$/
export const isAsset = (slug: string) => SLUG.test(slug)
const urlOf = (slug: string) => `/shapes/${SLUG.exec(slug)?.[1] ?? 'missing'}.svg`

const inlined = new Map<string, string>()
/** A data URI once preloaded (exports must be self-contained), otherwise the file. */
export const assetHref = (slug: string) => inlined.get(slug) ?? urlOf(slug)
export const assetUrl = urlOf

let index: Promise<LibraryShape[]> | null = null
type IndexFile = { id: string; name: string; shapes: [string, string, number, number][] }[]

export function loadShapeLibrary(): Promise<LibraryShape[]> {
  index ??= fetch('/shapes/index.json', { cache: 'no-cache' }).then(async r => {
    if (!r.ok) throw new Error('The shape library could not be loaded')
    return (await r.json() as IndexFile).flatMap(l => l.shapes.map(([id, name, width, height]) =>
      ({ slug: `shape:${l.id}/${id}`, name, library: l.name, width, height })))
  }).catch((e: unknown) => { index = null; throw e })
  return index
}

/** Reads the shapes a diagram uses, so an exported file needs nothing from the server. */
export async function preloadAssets(nodes: DiagramNode[]): Promise<void> {
  const wanted = [...new Set(nodes.map(n => n.slug))].filter(s => isAsset(s) && !inlined.has(s))
  await Promise.all(wanted.map(async slug => {
    const response = await fetch(urlOf(slug))
    const text = response.ok ? await response.text() : ''
    if (!text.startsWith('<svg')) throw new Error(`Shape not found: ${slug}`)
    let binary = ''
    for (const byte of new TextEncoder().encode(text)) binary += String.fromCharCode(byte)
    inlined.set(slug, `data:image/svg+xml;base64,${btoa(binary)}`)
  }))
}

/** Drawn size: natural proportions, kept between readable and reasonable. */
export function assetBox(node: DiagramNode): { width: number; height: number } {
  const size = (key: string) => {
    const v = node.config?.[key]
    return typeof v === 'number' && Number.isFinite(v) && v > 0 ? v : 80
  }
  const w = size('shapeWidth')
  const h = size('shapeHeight')
  const fit = Math.min(180 / w, 140 / h, Math.max(1, 64 / Math.max(w, h)))
  return { width: Math.max(4, Math.round(w * fit)), height: Math.max(4, Math.round(h * fit)) }
}
