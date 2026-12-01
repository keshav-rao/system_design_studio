import { Bot, Copy, Download, FileText } from 'lucide-react'
import { useEffect, useState } from 'react'
import { downloadBlob, fileSlug } from '../diagram/svg.ts'
import { buildPackage, kickoff, type AgentSource } from './package.ts'
import { zip } from './zip.ts'
import './agent.css'

const GUIDES: [string, string[]][] = [
  ['Claude Code', ['Download the package and unzip it into an empty folder.', 'Run claude in that folder.', 'Type /build-project. It reads the plan and continues task by task.']],
  ['Codex, Cursor, Copilot and others', ['Download the package and unzip it into an empty folder.', 'Open that folder in your coding agent.', 'Paste the start instruction. The agent follows AGENTS.md.']],
  ['ChatGPT, Claude or Gemini chat', ['Download the single file, or copy the full prompt.', 'Upload or paste it into a new chat.', 'Ask for task T01 first. Chat models write files but usually cannot run them.']],
]

export function AgentPanel({ source, origin }: { source: AgentSource; origin: string }) {
  const [files, setFiles] = useState<Record<string, string> | null>(null)
  const [error, setError] = useState('')
  const [done, setDone] = useState('')

  useEffect(() => {
    let live = true
    setFiles(null); setError(''); setDone('')
    if (source.nodes.length) buildPackage(source).then(f => { if (live) setFiles(f) }, (e: unknown) => { if (live) setError(e instanceof Error ? e.message : 'unknown error') })
    return () => { live = false }
  }, [source])

  if (!source.nodes.length) return <p className="result-muted">Add components first; there is nothing to hand to an agent yet.</p>
  const slug = fileSlug(source.name)
  const copy = (text: string, what: string) => navigator.clipboard.writeText(text).then(() => setDone(`${what} copied.`), () => setDone('Copying is blocked by the browser. Download the file instead.'))
  const tasks = files ? JSON.parse(files['plan/tasks.json']).length as number : 0

  return <div className="agent-panel">
    <p className="result-muted">Hand this project to an AI coding agent. The package holds the diagram, every connection and why it exists, all schemas, and an ordered build plan with checks, in formats Claude, GPT and other models understand. Built from {origin}.</p>
    {error && <p className="result-muted" role="alert">The package could not be created: {error}</p>}
    <div className="agent-actions">
      <button className="button button-primary" disabled={!files} onClick={() => files && downloadBlob(new Blob([zip(files) as BlobPart], { type: 'application/zip' }), `${slug}-agent.zip`)}><Download size={16}/> Download agent package</button>
      <button className="button button-secondary" disabled={!files} onClick={() => files && downloadBlob(new Blob([files['PROMPT.md']], { type: 'text/markdown' }), `${slug}-prompt.md`)}><FileText size={16}/> Download single file</button>
      <button className="button button-secondary" disabled={!files} onClick={() => files && void copy(files['PROMPT.md'], 'Full prompt')}><Copy size={16}/> Copy full prompt</button>
      <button className="button button-secondary" onClick={() => void copy(kickoff(source.name), 'Start instruction')}><Bot size={16}/> Copy start instruction</button>
    </div>
    <p className="agent-status" role="status">{done || (files ? `Ready: ${Object.keys(files).length} files, ${tasks} build tasks, ${source.edges.length} explained connections.` : error ? '' : 'Preparing the package…')}</p>
    <div className="agent-guides">{GUIDES.map(([title, steps]) => <section key={title}><h3>{title}</h3><ol>{steps.map(s => <li key={s}>{s}</li>)}</ol></section>)}</div>
    {files && <details className="connection-register"><summary>What is in the package ({Object.keys(files).length} files)</summary><ul className="agent-files">{Object.entries(files).map(([path, text]) => <li key={path}><code>{path}</code><span>{Math.max(1, Math.round(text.length / 1024))} KB</span></li>)}</ul></details>}
    <p className="result-muted">The agent does the building in your own tool and account; nothing is sent from here. Your brief is included, so remove anything confidential first. Agents make mistakes: review each phase and run the tests before using the result.</p>
  </div>
}
