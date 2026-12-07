import { BookOpen, BrainCircuit, LoaderCircle, Send, Trash2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api } from '../api/client'
import type { AdvisorMemoryEntryResponse } from '../types/api'

const STARTER_PROMPTS = [
  'What kind of caching method can we use in this project?',
  'Should we use horizontal or vertical DB scaling in this project?',
  'What load balancer method should we use in this project?',
  'Recommend caching, DB horizontal/vertical scaling, and load balancer methods for this project.',
]

export function AdvisorPanel({
  projectId,
  versionNumber,
}: {
  projectId: string
  versionNumber: number
}) {
  const [contextSummary, setContextSummary] = useState('')
  const [entries, setEntries] = useState<AdvisorMemoryEntryResponse[]>([])
  const [query, setQuery] = useState('')
  const [loading, setLoading] = useState(true)
  const [asking, setAsking] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    let live = true
    setLoading(true)
    setError('')
    void api
      .getProjectMemory(projectId)
      .then((res) => {
        if (!live) return
        setContextSummary(res.project_context_summary)
        setEntries(res.entries)
      })
      .catch((e: unknown) => {
        if (live) setError(e instanceof Error ? e.message : 'Could not load project memory.')
      })
      .finally(() => {
        if (live) setLoading(false)
      })
    return () => {
      live = false
    }
  }, [projectId])

  const submit = async (text = query) => {
    const trimmed = text.trim()
    if (trimmed.length < 2 || asking) return
    setAsking(true)
    setError('')
    try {
      const res = await api.askAdvisor(projectId, {
        query: trimmed,
        design_version: versionNumber,
        limit: 6,
        include_history: true,
      })
      setContextSummary(res.project_context_summary)
      setEntries((prev) => [
        ...prev,
        {
          id: res.entry_id ?? `${Date.now()}`,
          project_id: res.project_id,
          query: res.query,
          intent: res.detected_intents.join(','),
          answer: res.answer,
          recommendations: res.recommendations,
          citations: res.citations,
          created_at: new Date().toISOString(),
        },
      ])
      if (text === query) setQuery('')
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Advisor query failed.')
    } finally {
      setAsking(false)
    }
  }

  const clear = async () => {
    setError('')
    try {
      await api.clearProjectMemory(projectId)
      setEntries([])
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Could not clear project memory.')
    }
  }

  return (
    <div className="advisor-panel">
      <div className="advisor-context">
        <BrainCircuit size={16} />
        <div>
          <b>Active Project Memory ({entries.length} turn{entries.length === 1 ? '' : 's'})</b>
          <span>
            {loading
              ? 'Loading project context and RAG memory…'
              : contextSummary || 'Context ready. Ask a question grounded in System Design Primer.'}
          </span>
        </div>
        {entries.length > 0 && (
          <button
            className="button button-secondary button-small"
            onClick={() => void clear()}
            title="Clear project memory"
          >
            <Trash2 size={14} /> Clear memory
          </button>
        )}
      </div>

      <div className="advisor-starters">
        {STARTER_PROMPTS.map((prompt) => (
          <button
            key={prompt}
            className="advisor-chip"
            disabled={asking}
            onClick={() => void submit(prompt)}
          >
            {prompt}
          </button>
        ))}
      </div>

      <form
        className="advisor-form"
        onSubmit={(e) => {
          e.preventDefault()
          void submit()
        }}
      >
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Ask about caching methods, DB horizontal/vertical scaling, load balancing, or trade-offs for this project…"
          disabled={asking}
        />
        <button
          type="submit"
          className="button button-primary button-small"
          disabled={asking || query.trim().length < 2}
        >
          {asking ? <LoaderCircle className="spin" size={15} /> : <Send size={15} />}
          {asking ? 'Searching RAG…' : 'Ask'}
        </button>
      </form>

      {error && (
        <p className="result-muted" role="alert">
          {error}
        </p>
      )}

      {entries.length === 0 && !loading ? (
        <div className="advisor-empty">
          Ask any architecture question above. The advisor reads your project scale, components, and
          memory history, searches the System Design Primer RAG index, and returns tailored methods
          with source citations.
        </div>
      ) : (
        <div className="advisor-thread">
          {[...entries].reverse().map((entry) => (
            <article className="advisor-turn" key={entry.id}>
              <div className="advisor-question">
                <span className="section-kicker">{entry.intent.replace(/,/g, ' · ').toUpperCase()}</span>
                <h3>{entry.query}</h3>
              </div>

              {entry.recommendations.length > 0 && (
                <div className="advisor-recs">
                  {entry.recommendations.map((rec, i) => (
                    <section className="advisor-rec-card" key={`${entry.id}-${i}`}>
                      <span className="advisor-rec-topic">{rec.topic}</span>
                      <b>{rec.method}</b>
                      <p>{rec.fit_reason}</p>
                      {rec.implementation_notes.length > 0 && (
                        <ul>
                          {rec.implementation_notes.map((note) => (
                            <li key={note}>{note}</li>
                          ))}
                        </ul>
                      )}
                      {rec.tradeoffs.length > 0 && (
                        <small>Trade-offs: {rec.tradeoffs.join(' ')}</small>
                      )}
                    </section>
                  ))}
                </div>
              )}

              {entry.citations.length > 0 && (
                <details className="connection-register">
                  <summary>
                    <BookOpen size={13} /> RAG sources consulted ({entry.citations.length})
                  </summary>
                  <div>
                    {entry.citations.map((c, idx) => (
                      <article key={c.id ?? c.chunk_id ?? idx}>
                        <b>{c.source_title}</b>
                        <span>{c.snippet}</span>
                        <small>
                          {c.collection}
                          {c.section_path ? ` · ${c.section_path}` : ''}
                        </small>
                      </article>
                    ))}
                  </div>
                </details>
              )}
            </article>
          ))}
        </div>
      )}
    </div>
  )
}
