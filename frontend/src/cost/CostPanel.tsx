import { AlertTriangle, RefreshCw } from 'lucide-react'
import { COLORS, current, day, freshness, LEVEL, MATCH, moneyIn, type CostComponent, type CostReport, type CostSettings, type Currency, type ProviderId } from './model.ts'
import './cost.css'

type Props = { report: CostReport | null; error: string; loading: boolean; onRetry: () => void; settings: CostSettings; onChange: (s: CostSettings) => void; empty: boolean }

const unitPrice = (n: number) => `$${n === 0 ? '0' : n >= 0.01 ? Number(n.toPrecision(4)) : n.toFixed(12).replace(/0+$/, '')}`
const amount = (n: number) => (n < 10 ? Number(n.toPrecision(3)) : Math.round(n)).toLocaleString('en-US')

function Row({ c, of }: { c: CostComponent; of: (n: number) => string }) {
  if (c.status === 'none') return <div className="cost-row is-none"><span><b>{c.name}</b><small>{c.what}</small></span><span className="cost-amount">No charge</span></div>
  return <details className="cost-row">
    <summary><span><b>{c.name}</b><small>{c.what}{c.status === 'priced' ? ` · ${MATCH[c.match]}` : ''}</small></span>
      {c.status === 'priced' ? <span className="cost-amount"><b>{of(c.medium!)}</b><small>{of(c.low!)} to {of(c.high!)}</small></span> : <span className="cost-amount is-missing">Not available</span>}</summary>
    <div className="cost-why">
      {c.third_party && <p>The diagram shows {c.third_party.name}, which has no public machine-readable price list, so its own price is not shown{c.status === 'priced' ? '; this is the cloud’s equivalent' : ''}. See <a href={c.third_party.url} target="_blank" rel="noreferrer">its official prices</a>.</p>}
      {c.status === 'unavailable' && <p>No verified price for: {c.missing.join(', ')}. It is left out of the total instead of being guessed.</p>}
      {c.note && <p>{c.note}</p>}
      {c.lines.length > 0 && <div className="cost-scroll"><table><thead><tr><th>What is charged</th><th>Quantity</th><th>Average unit price</th><th>Monthly</th><th>Price source</th></tr></thead><tbody>
        {c.lines.map((l, i) => <tr key={i}><td>{l.text}<small>{l.description}</small></td><td>{amount(l.quantity)} {l.unit}</td><td>{unitPrice(l.unit_price)}</td><td>{of(l.monthly)}</td><td><a href={l.source} target="_blank" rel="noreferrer">{l.service}</a><small>SKU {l.sku} · {day(l.retrieved_at)}{l.stale ? ' · out of date' : ''}</small></td></tr>)}
      </tbody></table></div>}
    </div>
  </details>
}

export function CostPanel({ report: r, error, loading, onRetry, settings, onChange, empty }: Props) {
  if (empty) return <p className="result-muted">Add components first; there is nothing to price yet.</p>
  if (!r) return error ? <p className="cost-warn" role="alert"><AlertTriangle size={16}/> {error} <button className="button button-secondary button-small" onClick={onRetry}>Try again</button></p> : <p className="result-muted" role="status">Calculating…</p>
  const money = moneyIn(r, settings.currency)
  const { of } = money
  const col = current(r)
  const fresh = freshness(r)
  const region = r.regions.find(x => x.id === r.region)?.name ?? r.region
  const top = Math.max(1, ...(col?.breakdown ?? []).map(b => b.monthly))
  const open = r.providers.filter(p => p.available)
  // A total with pieces missing must not win a comparison.
  const cheapest = open.length > 1 && open.every(p => p.complete) ? open.reduce((a, b) => (b.medium! < a.medium! ? b : a)).id : null
  const answer = (id: string, value: string | number) => onChange({ ...settings, workload: { ...settings.workload, [id]: value } })
  const gone = col?.components?.filter(c => c.status === 'unavailable') ?? []

  return <div className="cost-panel">
    <div className="cost-controls">
      <label>Region<select value={r.region} onChange={e => onChange({ ...settings, region: e.target.value })}>{r.regions.map(x => <option key={x.id} value={x.id}>{x.name}</option>)}</select></label>
      <label>Price on<select value={r.provider ?? ''} onChange={e => onChange({ ...settings, provider: e.target.value as ProviderId })}>{!r.provider && <option value="">No prices yet</option>}{r.providers.map(p => <option key={p.id} value={p.id} disabled={!p.available}>{p.name}{p.drawn ? ' (as drawn)' : ''}{p.available ? '' : ' (unavailable)'}</option>)}</select></label>
      <label>Currency<select value={money.code} onChange={e => onChange({ ...settings, currency: e.target.value as Currency })}><option value="INR" disabled={!r.fx.INR}>₹ Indian rupee</option><option value="USD">$ US dollar</option></select></label>
      <span className="cost-state" role="status">{loading ? 'Updating…' : r.prices.syncing ? `Collecting official prices: ${r.prices.progress} of ${r.prices.jobs} sources` : ''}</span>
    </div>
    {error && <p className="cost-warn" role="alert"><AlertTriangle size={16}/> {error} Showing the last result. <button className="button button-secondary button-small" onClick={onRetry}><RefreshCw size={13}/> Try again</button></p>}
    {!col ? <p className="result-muted">{r.prices.syncing ? `Prices for ${region} are being collected from the providers. This page fills in by itself, usually within three minutes.` : `No verified prices are stored for ${region}, so no estimate is shown.`}</p> : <>
      <div className="cost-scenarios">{([['Low', col.low!, 'Lighter usage'], ['Medium', col.medium!, 'Expected usage'], ['High', col.high!, 'Peak usage']] as const).map(([name, v, note]) => <div key={name} className={name === 'Medium' ? 'is-main' : ''}><span>{name}</span><strong>{of(v)}</strong><small>{note}, per month</small></div>)}</div>
      <p className="cost-sub">Approximate, {col.name} in {region} ({col.place}), list prices before tax. With one-year commitments: <b>{of(col.reserved!)}</b> a month.{fresh && <> Prices last confirmed {day(fresh.oldest)}.</>}</p>
      {fresh && fresh.stale > 0 && <p className="cost-warn"><AlertTriangle size={16}/> {fresh.stale} of the prices used have not been confirmed for over three days.</p>}
      {gone.length > 0 && <p className="cost-warn"><AlertTriangle size={16}/> This total leaves out {gone.map(c => c.name).join(', ')}: no verified price.</p>}

      {r.questions.length > 0 && <section><h3>Your workload</h3><p className="result-muted">Only questions that change this design’s bill are asked. Amounts show what each answer would cost.</p>
        <div className="cost-questions">{r.questions.map(q => <label key={q.id}>{q.question}{!r.answered.includes(q.id) && <em>Assumed</em>}<select value={String(q.value)} onChange={e => { const o = q.options.find(x => String(x.value) === e.target.value); if (o) answer(q.id, o.value) }}>{q.options.map(o => <option key={String(o.value)} value={String(o.value)}>{o.label}: {of(o.monthly)}</option>)}</select></label>)}</div>
        {r.confidence!.missing.length > 0 && <button className="button button-secondary button-small" onClick={() => onChange({ ...settings, workload: { ...settings.workload, ...Object.fromEntries(r.questions.map(q => [q.id, q.value])) } })}>Use these assumptions</button>}
      </section>}

      <section><h3>Where the money goes</h3><div className="cost-bars">{col.breakdown!.map(b => { const part = col.medium ? b.monthly / col.medium * 100 : 0; return <div key={b.category} title={`${b.category}: ${of(b.monthly)} a month, ${part.toFixed(1)}%`}><span>{b.category}</span><i><u style={{ width: `${b.monthly / top * 100}%`, background: COLORS[b.category] }}/></i><b>{part > 0 && part < 1 ? '<1' : Math.round(part)}%</b><small>{of(b.monthly)}</small></div> })}</div></section>

      <section><h3>What each part costs</h3><p className="result-muted">Every box of the diagram, per month at expected usage. Open one to see the calculation and its price source.</p><div className="cost-list">{col.components!.map(c => <Row key={c.id} c={c} of={of}/>)}</div></section>
    </>}

    <section><h3>Compare providers</h3><div className="cost-scroll"><table><thead><tr><th>Provider</th><th>Low</th><th>Medium</th><th>High</th><th>1-year commitment</th><th>Coverage</th></tr></thead><tbody>
      {r.providers.map(p => <tr key={p.id}><td><b>{p.name}</b>{p.drawn && <small>The cloud in your diagram</small>}{p.id === cheapest && <small>Lowest estimate</small>}</td>
        {p.available ? <><td>{of(p.low!)}</td><td>{of(p.medium!)}</td><td>{of(p.high!)}</td><td>{of(p.reserved!)}</td><td>{p.complete ? 'Every item priced' : `${p.unpriced!.length} without a price: ${p.unpriced!.map(id => p.components!.find(c => c.id === id)?.name ?? id).join(', ')}`}</td></> : <td colSpan={5}>{p.reason}</td>}</tr>)}
    </tbody></table></div></section>

    {r.savings.length > 0 && <section><h3>How to make it cheaper</h3><p className="result-muted">Each idea was priced by running the calculation again with that change. They overlap, so savings cannot be added together.</p><div className="cost-savings">{r.savings.map(s => <article key={s.title}><b>{s.title}</b>{s.saved !== null && <strong>Saves {of(s.saved)} a month ({Math.round(s.percent!)}%)</strong>}<p>{s.saved === null ? `Delivery is the largest lever here. ${s.tradeoff}` : s.change}</p>{s.saved !== null && <small>Trade-off: {s.tradeoff}</small>}</article>)}</div></section>}

    {r.confidence && <section><h3>Confidence: {LEVEL[r.confidence.level]}</h3><ul className="cost-notes">{r.confidence.reasons.map(x => <li key={x}>{x}</li>)}{r.confidence.missing.map(x => <li key={x}>Not answered yet: {x}</li>)}</ul></section>}

    <details className="connection-register cost-more"><summary>Assumptions and what is not included</summary><div className="cost-columns"><ul className="cost-notes">{r.assumptions.map(x => <li key={x}>{x}</li>)}</ul><ul className="cost-notes">{r.excluded.map(x => <li key={x}>Not included: {x}</li>)}</ul></div></details>
    <details className="connection-register cost-more"><summary>Where prices come from</summary><div className="cost-columns"><ul className="cost-notes">{r.prices.sources.map(s => <li key={s.id}><b>{s.name}</b>: {!s.configured ? 'not connected; its official catalog needs an API key.' : `${s.ok} of ${s.services} price lists read in full${s.updated_at ? `, last updated ${day(s.updated_at)}` : ''}.`}{s.problems.map(p => <small key={p.service}>{p.service}: {p.message}</small>)}</li>)}{r.fx.INR && <li>1 US dollar = ₹{r.fx.INR.rate.toFixed(2)} ({r.fx.INR.description})</li>}</ul>
      <ul className="cost-notes">{r.prices.unavailable.map(u => <li key={u.name}><a href={u.url} target="_blank" rel="noreferrer">{u.name}</a>: no public price API, so no price is shown</li>)}</ul></div></details>
  </div>
}
