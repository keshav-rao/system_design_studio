import { Download } from 'lucide-react'
import { useEffect, useRef, useState, type MouseEvent, type ReactNode } from 'react'
import { downloadBlob, svgToPng } from './svg.ts'
import './diagram.css'

type Props = { svg: string; name: string; error?: string; actions?: ReactNode; onSelect?: (pick: { node?: string; edge?: string } | null) => void }

/** Shows a generated drawing: zoom to fit, trace on hover, select on click, export. */
export function SvgPanel({ svg, name, error, actions, onSelect }: Props) {
  const [fit, setFit] = useState(true)
  const [failed, setFailed] = useState('')
  const host = useRef<HTMLDivElement>(null)

  // Set the markup once per drawing, so it is never rebuilt while tracing.
  useEffect(() => { if (host.current && svg) host.current.innerHTML = svg }, [svg])

  const under = (event: MouseEvent) => (event.target as Element).closest<SVGElement>('[data-node],[data-edge]')
  // Hovering dims everything that is not part of the component's or arrow's path.
  const trace = (event: MouseEvent) => {
    const root = host.current
    if (!root) return
    const hit = under(event)
    const { node, edge } = hit?.dataset ?? {}
    root.classList.toggle('tracing', event.type !== 'mouseleave' && !!hit)
    const lit = new Set<string>(node ? [node] : [])
    root.querySelectorAll<SVGElement>('[data-edge]').forEach(el => {
      const { s = '', t = '' } = el.dataset
      const on = edge ? el.dataset.edge === edge : s === node || t === node
      el.classList.toggle('on', on)
      if (on) { lit.add(s); lit.add(t) }
    })
    root.querySelectorAll<SVGElement>('[data-node]').forEach(el => el.classList.toggle('on', lit.has(el.dataset.node ?? '')))
  }
  const select = (event: MouseEvent) => {
    const { node, edge } = under(event)?.dataset ?? {}
    onSelect?.(node || edge ? { node, edge } : null)
  }
  const savePng = () => { svgToPng(svg).then(b => downloadBlob(b, `${name}.png`), () => setFailed('PNG export failed')) }
  const problem = error || failed

  return <>
    <div className="diagram-actions">
      <button className="button button-secondary button-small" onClick={() => setFit(f => !f)}>{fit ? 'Actual size' : 'Fit to width'}</button>
      <button className="button button-secondary button-small" disabled={!svg} onClick={() => downloadBlob(new Blob([svg], { type: 'image/svg+xml' }), `${name}.svg`)}><Download size={14}/> Export SVG</button>
      <button className="button button-secondary button-small" disabled={!svg} onClick={savePng}><Download size={14}/> Export PNG</button>
      {actions}
    </div>
    {problem && <p className="result-muted" role="alert">Could not draw this diagram: {problem}</p>}
    {svg
      ? <div key="svg" ref={host} className={`architecture-svg diagram${fit ? ' fit' : ''}${onSelect ? ' selectable' : ''}`} onMouseOver={trace} onMouseLeave={trace} onClick={select}/>
      : !problem && <div key="wait" className="architecture-svg diagram"><div className="diagram-status">Arranging components…</div></div>}
  </>
}
