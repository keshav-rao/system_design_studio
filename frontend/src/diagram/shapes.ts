// Flat vector shapes. Each has an outline inset so arrows touch the real edge.
import { assetBox, assetHref } from './assets.ts'
import { hostingOf, hostLogo, iconRow, iconsFor, iconSvg, productOf, techLogo } from './icons.ts'
import { nodeName, wrapText, type DiagramNode, type ShapeKind } from './model.ts'

export const INK = '#2f3640'
const FILL: Record<ShapeKind, string> = {
  client: '#ffffff', cdn: '#f1f3f5', gateway: '#f1f3f5', vm: '#fbc98a', worker: '#fde3c4',
  queue: '#ff9d8f', database: '#bfe0f7', warehouse: '#bfe0f7', cache: '#dceefb',
  bucket: '#c3e6a1', external: '#ff9d8f', band: '#eaf3fc', asset: 'none',
}

export const esc = (s: string) =>
  s.replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&apos;' }[c] ?? c))

const assetLabel = (node: DiagramNode) => wrapText(nodeName(node), 22, 2)

export const nodeSize = (kind: ShapeKind, ports = 1, node?: DiagramNode): { width: number; height: number } => {
  if (kind === 'asset' && node) {
    const box = assetBox(node)
    const rows = assetLabel(node)
    return {
      width: Math.ceil(Math.max(box.width, ...rows.map(r => r.length * 6.6)) + 8),
      height: Math.max(box.height + 8 + rows.length * 14, ports * 20 + 16),
    }
  }
  const base: Record<ShapeKind, [number, number]> = {
    client: [164, 108], cdn: [168, 104], gateway: [176, 108], vm: [176, 116], worker: [196, 116], queue: [180, 108],
    database: [160, 132], warehouse: [180, 110], cache: [164, 108], bucket: [172, 126], external: [176, 112], band: [600, 46], asset: [120, 110],
  }
  const [width, height] = base[kind]
  // Busy components grow so each arrow gets its own attachment point.
  return { width, height: Math.max(height, ports * 20 + 16) }
}

/** Horizontal distance from the bounding box to the outline at offset y. */
export function outlineInset(kind: ShapeKind, side: 'left' | 'right', y: number, h: number): number {
  const t = Math.min(1, Math.max(0, y / h))
  const curve = (r: number) => r * (1 - Math.sqrt(Math.max(0, 1 - (2 * t - 1) ** 2)))
  switch (kind) {
    case 'gateway': return 18 * Math.abs(2 * t - 1)
    case 'cdn': return curve(22)
    case 'bucket': return 24 * t
    case 'queue': case 'warehouse': return curve(14)
    // quadratic side: same bend on both ends, so the right edge is concave
    case 'cache': return side === 'left' ? 12 * (1 - 4 * t * (1 - t)) : 12 * 4 * t * (1 - t)
    case 'worker': return side === 'left' ? 0 : 34 * Math.abs(2 * t - 1)
    default: return 0
  }
}

/** SVG markup for one component, drawn in a local 0,0 coordinate system. */
export function shapeSvg(node: DiagramNode, kind: ShapeKind, w: number, h: number): string {
  if (kind === 'asset') {
    const box = assetBox(node)
    const rows = assetLabel(node)
    const top = Math.max(0, (h - box.height - 8 - rows.length * 14) / 2)
    return `<rect width="${w}" height="${h}" fill="#fff" fill-opacity="0"/><image data-icon="asset" href="${esc(assetHref(node.slug))}" x="${(w - box.width) / 2}" y="${top}" width="${box.width}" height="${box.height}" preserveAspectRatio="none"/>`
      + rows.map((row, i) => `<text x="${w / 2}" y="${top + box.height + 15 + i * 14}" text-anchor="middle" font-size="12" fill="#15191e">${esc(row)}</text>`).join('')
  }
  const s = `fill="${FILL[kind]}" stroke="${INK}" stroke-width="1.3" stroke-linejoin="round"`
  const line = `fill="none" stroke="${INK}" stroke-width="1.3"`
  const icons = iconsFor(node)
  const product = productOf(node)
  const named = (p: string) => p && !nodeName(node).toLowerCase().includes(p.toLowerCase()) ? p : ''
  const n = node.replicas && node.replicas > 1 ? `×${node.replicas}` : ''

  /** Icon above a wrapped name above an optional small line, centred as one block. */
  const block = (cx: number, cy: number, max: number, sub = '', size = 30) => {
    const rows = wrapText(nodeName(node), max, 3)
    const iconH = rows.length > 2 ? size - 6 : size
    const total = iconH + 4 + rows.length * 14 + (sub ? 12 : 0)
    const top = cy - total / 2
    const text = top + iconH + 4 + 11
    return iconRow(icons, cx, top + iconH / 2, iconH)
      + rows.map((row, i) => `<text x="${cx}" y="${text + i * 14}" text-anchor="middle" font-size="12" fill="#15191e">${esc(row)}</text>`).join('')
      + (sub ? `<text x="${cx}" y="${text + rows.length * 14 - 1}" text-anchor="middle" font-size="9.5" fill="#4b535d">${esc(sub)}</text>` : '')
  }
  const cx = w / 2
  const cy = h / 2
  switch (kind) {
    // The devices are the picture; a light backdrop only marks where arrows attach.
    case 'client':
      return `<rect width="${w}" height="${h}" rx="18" fill="#f8fafc" stroke="#c3ccd6" stroke-width="1.2"/>${block(cx, cy, 20, '', 44)}`
    case 'cdn':
      return `<path d="M22 0H${w - 22}A22 ${cy} 0 0 1 ${w - 22} ${h}H22A22 ${cy} 0 0 1 22 0Z" ${s}/>${block(cx, cy, 19, named(product), 38)}`
    case 'gateway':
      return `<polygon points="18,0 ${w - 18},0 ${w},${cy} ${w - 18},${h} 18,${h} 0,${cy}" ${s}/>${block(cx, cy, 18, n, 38)}`
    case 'worker': {
      const tech = techLogo(node)
      return `<path d="M0 0H${w - 34}L${w} ${cy}L${w - 34} ${h}H0Z" ${s}/><line x1="12" y1="0" x2="12" y2="${h}" ${line}/>`
        + (tech && !icons.includes(tech) ? iconSvg(tech, w - 48, 15, 18, 18) : '')
        + block((w - 14) / 2, cy, 18, [hostingOf(node) || 'worker', n].filter(Boolean).join(' '))
    }
    case 'queue':
    case 'warehouse':
      return `<path d="M14 0H${w - 14}A14 ${cy} 0 0 1 ${w - 14} ${h}H14A14 ${cy} 0 0 1 14 0Z" ${s}/><path d="M${w - 14} 0A14 ${cy} 0 0 0 ${w - 14} ${h}" ${line}/>${block(cx - 8, cy, 19, named(product), 42)}`
    case 'database':
      return `<path d="M0 12A${cx} 12 0 0 1 ${w} 12V${h - 12}A${cx} 12 0 0 1 0 ${h - 12}Z" ${s}/><path d="M0 12A${cx} 12 0 0 0 ${w} 12" ${line}/>${block(cx, cy + 9, 19, named(product), 46)}`
    case 'cache':
      return `<path d="M12 0H${w}Q${w - 24} ${cy} ${w} ${h}H12Q-12 ${cy} 12 0Z" ${s}/>${block(cx - 4, cy, 18, named(product), 42)}`
    case 'bucket':
      return `<path d="M0 0L24 ${h}H${w - 24}L${w} 0Z" ${s}/><path d="M0 0H${w}L${w - 2.6} 10H2.6Z" ${line}/>${block(cx, cy + 4, 17, named(product), 38)}`
    case 'external':
      return `<path d="M0 0H${w - 16}L${w} 16V${h}H0Z" ${s}/><path d="M${w - 16} 0V16H${w}" ${line}/>${block(cx, cy, 20, 'external service', 34)}`
    case 'band':
      return `<rect width="${w}" height="${h}" rx="${Math.min(22, h / 2)}" ${s}/>${iconRow(icons, 34, cy, 26)}<text x="${cx}" y="${cy - 2}" text-anchor="middle" font-size="12.5" fill="#15191e">${esc(nodeName(node))}</text><text x="${cx}" y="${cy + 13}" text-anchor="middle" font-size="10" fill="#4b535d">${esc(node.rationale ?? '')}</text>`
    default: {
      const host = hostLogo(node)
      const tech = techLogo(node)
      const title = [hostingOf(node).replace(/ \(.*\)$/, '') || 'VM', n].filter(Boolean).join(' ')
      return `<rect width="${w}" height="${h}" ${s}/>`
        + (host ? iconSvg(host, 15, 12, 15, 15) : '')
        + `<text x="${host ? 27 : 8}" y="16" font-size="10" fill="#3b2a14">${esc(title)}</text>`
        + (tech && !icons.includes(tech) ? iconSvg(tech, w - 19, 12, 24, 16) : '')
        + `<rect x="8" y="24" width="${w - 16}" height="${h - 32}" fill="#fff" stroke="${INK}" stroke-width="1.2"/>${block(cx, 24 + (h - 32) / 2, 20, '', 36)}`
    }
  }
}
