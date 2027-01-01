// Flat 2D architecture infographic: pure SVG text, used on screen and for exports.
import { layoutDiagram, type DiagramLayout, type Point, type RoutedEdge } from './layout.ts'
import { esc, INK, shapeSvg } from './shapes.ts'
import { preloadAssets } from './assets.ts'
import { FLOWS, type DiagramEdge, type DiagramNode, type Flow } from './model.ts'

const FONT = 'Inter, Roboto, Helvetica, Arial, sans-serif'
const arrowId = (f: Flow) => `diagram-arrow-${f}`
const r = (n: number) => Math.round(n * 10) / 10

export const pathOf = (points: Point[]) => points.map((p, i) => `${i ? 'L' : 'M'}${r(p.x)} ${r(p.y)}`).join('')

export function crossings(edges: { id: string; points: Point[] }[]): Map<string, Point[]> {
  const result = new Map<string, Point[]>()
  const segments = edges.flatMap(e => e.points.slice(1).map((b, i) => ({ id: e.id, a: e.points[i], b })))
  const vertical = segments.filter(s => s.a.x === s.b.x)
  for (const h of segments.filter(s => s.a.y === s.b.y)) {
    for (const v of vertical) {
      if (v.id === h.id) continue
      const inX = v.a.x > Math.min(h.a.x, h.b.x) + 5 && v.a.x < Math.max(h.a.x, h.b.x) - 5
      const inY = h.a.y > Math.min(v.a.y, v.b.y) + 1 && h.a.y < Math.max(v.a.y, v.b.y) - 1
      if (inX && inY) result.set(h.id, [...(result.get(h.id) ?? []), { x: v.a.x, y: h.a.y }])
    }
  }
  return result
}

/** Horizontal runs hop over verticals, so a crossing never reads as a junction. */
export function pathWithHops(points: Point[], hops: Point[]): string {
  let d = `M${r(points[0].x)} ${r(points[0].y)}`
  for (let i = 1; i < points.length; i++) {
    const a = points[i - 1]
    const b = points[i]
    if (a.y === b.y) {
      const dir = b.x > a.x ? 1 : -1
      let from = a.x
      hops.filter(h => h.y === a.y && (h.x - a.x) * (h.x - b.x) < 0)
        .sort((m, n) => (m.x - n.x) * dir)
        .forEach(h => {
          if ((h.x - from) * dir < 4 || (b.x - h.x) * dir < 4) return
          d += `H${r(h.x - 4 * dir)}a4 4 0 0 ${dir > 0 ? 1 : 0} ${8 * dir} 0`
          from = h.x + 4 * dir
        })
    }
    d += `L${r(b.x)} ${r(b.y)}`
  }
  return d
}

function brace(x: number, y: number, w: number): string {
  const m = x + w / 2
  return `M${x} ${y + 12}q0 -7 7 -7H${m - 7}q7 0 7 -6q0 6 7 6H${x + w - 7}q7 0 7 7`
}

export function layoutToSvg(l: DiagramLayout, title: string, version?: number): string {
  const hops = crossings(l.edges)
  const lanes = l.lanes.map(lane => {
    const shade = lane.title.startsWith('Async')
      ? `<rect x="${r(lane.x - 12)}" y="${r(lane.y - 12)}" width="${r(lane.width + 24)}" height="${r(lane.height + 24)}" fill="#ececec"/>` : ''
    return `${shade}<path d="${brace(lane.x, 80, lane.width)}" fill="none" stroke="${INK}" stroke-width="1.2"/><text x="${r(lane.x + lane.width / 2)}" y="70" text-anchor="middle" font-size="14" font-weight="700" fill="#15191e">${esc(lane.title)}</text>`
  }).join('')
  const platform = l.platform
    ? `<rect x="${r(l.platform.x)}" y="${l.platform.y}" width="${r(l.platform.width)}" height="${r(l.platform.height)}" fill="none" stroke="${INK}" stroke-width="1.3"/><text x="${r(l.platform.x + 10)}" y="45" font-size="13" font-weight="700" fill="#15191e">Platform boundary</text>` : ''
  const ends = (e: RoutedEdge) => `data-edge="${esc(e.id)}" data-s="${esc(e.source)}" data-t="${esc(e.target)}"`
  const wires = l.edges.map(e =>
    `<g ${ends(e)}><path d="${pathWithHops(e.points, hops.get(e.id) ?? [])}" fill="none" stroke="${FLOWS[e.flow].color}" stroke-width="1.35" stroke-linejoin="round"${e.async ? ' stroke-dasharray="5 3"' : ''} marker-end="url(#${arrowId(e.flow)})"${e.bidirectional ? ` marker-start="url(#${arrowId(e.flow)})"` : ''}/><path d="${pathOf(e.points)}" fill="none" stroke="transparent" stroke-width="9" pointer-events="stroke"/><title>${esc(e.title)}</title></g>`).join('')
  const labels = l.edges.filter(e => e.label).map(e => {
    const b = e.label!
    const overAsync = l.lanes.some(x => x.title.startsWith('Async') && b.x + b.width / 2 > x.x - 12 && b.x + b.width / 2 < x.x + x.width + 12
      && b.y > x.y - 12 && b.y + b.height < x.y + x.height + 12)
    return `<g ${ends(e)}><rect x="${r(b.x)}" y="${r(b.y)}" width="${b.width}" height="${b.height}" fill="${overAsync ? '#ececec' : '#fff'}"/>${b.lines.map((t, i) =>
      `<text x="${r(b.x + b.width / 2)}" y="${r(b.y + 11 + i * 12)}" text-anchor="middle" font-size="${i ? 10.5 : 9.5}" ${i ? 'fill="#23292f"' : `font-weight="700" fill="${FLOWS[e.flow].color}"`}>${esc(t)}</text>`).join('')}<title>${esc(e.title)}</title></g>`
  }).join('')
  const nodes = l.nodes.map(n =>
    `<g data-node="${esc(n.node.id)}" transform="translate(${r(n.x)} ${r(n.y)})">${shapeSvg(n.node, n.kind, n.width, n.height)}<title>${esc(`${n.node.label || n.node.slug} · ${n.node.slug}${n.node.rationale ? `\n${n.node.rationale}` : ''}`)}</title></g>`).join('')
  const ky = l.height - 52
  const fy = l.height - 26
  const key = [['#fbc98a', 'Compute'], ['#c3e6a1', 'Object storage'], ['#bfe0f7', 'Databases & caches'], ['#ff9d8f', 'Queues & external'], ['#f1f3f5', 'Clients & gateways']]
    .map(([fill, name], i) => `<rect x="${36 + i * 145}" y="${ky - 10}" width="13" height="13" fill="${fill}" stroke="${INK}"/><text x="${55 + i * 145}" y="${ky}" font-size="11" fill="#23292f">${esc(name)}</text>`).join('')
    + (Object.keys(FLOWS) as Flow[]).map((f, i) => `<path d="M${36 + i * 170} ${fy - 4}h30" stroke="${FLOWS[f].color}" stroke-width="1.6"${f === 'event' ? ' stroke-dasharray="5 3"' : ''} marker-end="url(#${arrowId(f)})"/><text x="${74 + i * 170}" y="${fy}" font-size="11" fill="#23292f">${esc(FLOWS[f].name)}</text>`).join('')
  const width = Math.ceil(Math.max(l.width, 1500))
  // Title block, as on an engineering drawing.
  const bx = width - 412
  const by = l.height - 70
  const block = `<rect x="${bx}" y="${by}" width="376" height="54" fill="#fff" stroke="${INK}"/><path d="M${bx + 256} ${by}v54M${bx + 256} ${by + 27}h120" stroke="${INK}"/><text x="${bx + 10}" y="${by + 22}" font-size="12" font-weight="700" fill="#15191e">${esc(title.length > 38 ? `${title.slice(0, 37)}…` : title)}</text><text x="${bx + 10}" y="${by + 41}" font-size="11" fill="#5c6773">System architecture (logical view)</text><text x="${bx + 266}" y="${by + 18}" font-size="11" fill="#15191e">${version ? `Version ${version}` : 'Draft'}</text><text x="${bx + 266}" y="${by + 45}" font-size="11" fill="#5c6773">For review</text>`
  const markers = (Object.keys(FLOWS) as Flow[]).map(f => `<marker id="${arrowId(f)}" viewBox="0 0 10 10" refX="9.5" refY="5" markerWidth="8" markerHeight="8" markerUnits="userSpaceOnUse" orient="auto-start-reverse"><path d="M0 1L10 5L0 9z" fill="${FLOWS[f].color}"/></marker>`).join('')
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${Math.ceil(l.height)}" viewBox="0 0 ${width} ${Math.ceil(l.height)}" role="img" aria-label="${esc(title)}: ${l.nodes.length} components, ${l.edges.length} drawn connections" font-family="${FONT}"><defs>${markers}</defs><rect width="100%" height="100%" fill="#fff"/>${platform}${lanes}${wires}${labels}${nodes}${key}${block}</svg>`
}

export async function renderDiagram(title: string, nodes: DiagramNode[], edges: DiagramEdge[], version?: number): Promise<string> {
  await preloadAssets(nodes)
  return layoutToSvg(await layoutDiagram(nodes, edges), title, version)
}

export function downloadBlob(blob: Blob, name: string) {
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = name
  a.click()
  window.setTimeout(() => URL.revokeObjectURL(a.href), 1000)
}

export const fileSlug = (s: string) => s.toLowerCase().replace(/\W+/g, '-').replace(/^-|-$/g, '') || 'architecture'

export async function svgToPng(svg: string): Promise<Blob> {
  const url = URL.createObjectURL(new Blob([svg], { type: 'image/svg+xml' }))
  try {
    const img = new Image()
    img.src = url
    await img.decode()
    // 2x for print sharpness, capped below browser canvas limits.
    const scale = Math.min(2, 8000 / Math.max(img.width, img.height))
    const canvas = document.createElement('canvas')
    canvas.width = Math.round(img.width * scale)
    canvas.height = Math.round(img.height * scale)
    const ctx = canvas.getContext('2d')
    if (!ctx) throw new Error('Canvas is unavailable')
    ctx.drawImage(img, 0, 0, canvas.width, canvas.height)
    return await new Promise((resolve, reject) =>
      canvas.toBlob(b => (b ? resolve(b) : reject(new Error('PNG export failed'))), 'image/png'))
  } finally {
    URL.revokeObjectURL(url)
  }
}

export async function svgToJpg(svg: string): Promise<Blob> {
  const url = URL.createObjectURL(new Blob([svg], { type: 'image/svg+xml' }))
  try {
    const img = new Image()
    img.src = url
    await img.decode()
    const scale = Math.min(2, 8000 / Math.max(img.width, img.height))
    const canvas = document.createElement('canvas')
    canvas.width = Math.round(img.width * scale)
    canvas.height = Math.round(img.height * scale)
    const ctx = canvas.getContext('2d')
    if (!ctx) throw new Error('Canvas is unavailable')
    ctx.fillStyle = '#ffffff'
    ctx.fillRect(0, 0, canvas.width, canvas.height)
    ctx.drawImage(img, 0, 0, canvas.width, canvas.height)
    return await new Promise((resolve, reject) =>
      canvas.toBlob(b => (b ? resolve(b) : reject(new Error('JPG export failed'))), 'image/jpeg', 0.94))
  } finally {
    URL.revokeObjectURL(url)
  }
}

export function renderHtmlReport(opts: {
  title: string
  version: number
  lldSvg: string
  architectureSvg: string
  workflowSvg?: string
  workflowSvgs?: { title: string; description?: string; svg: string }[]
  sagaNotes?: { title: string; states: string[]; rules: [string, string][] }
  architectureAlternatives?: { name: string; when: string; stack: string; tradeoffs: string }[]
  lldClasses: { name: string; stereotype: string; pattern: string; module: string; attributes: string[]; methods: string[]; notes: string }[]
  nodes: { label: string; slug: string; layer: string; description: string }[]
}): string {
  const rows = opts.lldClasses.map(c => `<tr>
    <td><code>${esc(c.name)}</code></td>
    <td>«${esc(c.stereotype)}»</td>
    <td>${esc(c.pattern)}<br><small>${esc(c.module)}</small></td>
    <td><pre>${esc(c.attributes.join('\n') || '—')}</pre></td>
    <td><pre>${esc(c.methods.join('\n') || '—')}</pre></td>
    <td>${esc(c.notes)}</td>
  </tr>`).join('')
  const compRows = opts.nodes.map(n => `<tr>
    <td><b>${esc(n.label)}</b></td>
    <td>${esc(n.layer)}</td>
    <td><code>${esc(n.slug)}</code></td>
    <td>${esc(n.description || '—')}</td>
  </tr>`).join('')
  const wfSections = opts.workflowSvgs?.length
    ? opts.workflowSvgs.map((wf, i) => `<section>
    <h2>0${opts.workflowSvgs!.length > 1 ? `.${i + 1}` : ''}. App Logic Workflow — ${esc(wf.title)}</h2>
    ${wf.description ? `<p class="lead">${esc(wf.description)}</p>` : ''}
    <div class="svg-wrap">${wf.svg}</div>
  </section>`).join('\n')
    : opts.workflowSvg
      ? `<section>
    <h2>0. App Logic Workflow</h2>
    <div class="svg-wrap">${opts.workflowSvg}</div>
  </section>`
      : ''
  const sagaSection = opts.sagaNotes ? `<section>
    <h2>${esc(opts.sagaNotes.title)}</h2>
    <p class="lead">Lifecycle: <code>${esc(opts.sagaNotes.states.join(' → '))}</code></p>
    <table>
      <thead><tr><th>Scenario / Transition Rule</th><th>Expected System Behavior</th></tr></thead>
      <tbody>${opts.sagaNotes.rules.map(([q, a]) => `<tr><td><b>${esc(q)}</b></td><td>${esc(a)}</td></tr>`).join('')}</tbody>
    </table>
  </section>` : ''
  const altSection = opts.architectureAlternatives?.length ? `<section>
    <h2>5. Architecture Options &amp; Workload Justification</h2>
    <table>
      <thead><tr><th>Option</th><th>When to Use</th><th>Core Stack</th><th>Trade-offs</th></tr></thead>
      <tbody>${opts.architectureAlternatives.map(o => `<tr><td><b>${esc(o.name)}</b></td><td>${esc(o.when)}</td><td>${esc(o.stack)}</td><td>${esc(o.tradeoffs)}</td></tr>`).join('')}</tbody>
    </table>
  </section>` : ''
  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>${esc(opts.title)} — System Design Export</title>
<style>
  body{margin:0;padding:32px;font-family:Inter,system-ui,-apple-system,sans-serif;background:#f8fafc;color:#0f172a;line-height:1.5}
  main{max-width:1280px;margin:0 auto;display:grid;gap:28px}
  header{border-bottom:2px solid #e2e8f0;padding-bottom:14px}
  header h1{margin:0 0 4px;font-size:26px}
  header p{margin:0;color:#475569;font-size:13px}
  section{background:#fff;border:1px solid #cbd5e1;border-radius:10px;padding:20px;box-shadow:0 1px 3px rgba(15,23,42,.04)}
  h2{margin:0 0 14px;font-size:17px;color:#0f172a}
  .lead{margin:-6px 0 12px;color:#475569;font-size:13px}
  .svg-wrap{overflow:auto;border:1px solid #e2e8f0;border-radius:8px;padding:12px;background:#fff}
  .svg-wrap svg{max-width:100%;height:auto;display:block}
  table{width:100%;border-collapse:collapse;font-size:12.5px}
  th,td{text-align:left;padding:8px 10px;border-bottom:1px solid #e2e8f0;vertical-align:top}
  th{background:#f1f5f9;font-weight:600;color:#334155}
  pre{margin:0;font:11.5px ui-monospace,Consolas,monospace;white-space:pre-wrap}
  code{font:12px ui-monospace,Consolas,monospace;color:#0f766e}
  small{color:#64748b}
</style>
</head>
<body>
<main>
  <header>
    <h1>${esc(opts.title)}</h1>
    <p>System Design Studio Export · Design v${opts.version} · Generated ${new Date().toISOString().slice(0, 10)}</p>
  </header>
  ${wfSections}
  ${sagaSection}
  <section>
    <h2>1. Low-Level Design (UML Class Diagram)</h2>
    <div class="svg-wrap">${opts.lldSvg}</div>
  </section>
  <section>
    <h2>2. Technical LLD Specification Table</h2>
    <table>
      <thead><tr><th>Class / Interface</th><th>Stereotype</th><th>Pattern &amp; Module</th><th>Attributes</th><th>Methods</th><th>Concurrency &amp; SOLID Notes</th></tr></thead>
      <tbody>${rows}</tbody>
    </table>
  </section>
  <section>
    <h2>3. High-Level System Architecture (HLD)</h2>
    <div class="svg-wrap">${opts.architectureSvg}</div>
  </section>
  <section>
    <h2>4. Architecture Components</h2>
    <table>
      <thead><tr><th>Component</th><th>Layer</th><th>Technology</th><th>Responsibility</th></tr></thead>
      <tbody>${compRows}</tbody>
    </table>
  </section>
  ${altSection}
</main>
</body>
</html>`
}
