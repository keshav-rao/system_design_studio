import { Boxes, FolderOpen, Plus, Search, SquareDashedMousePointer, Trash2 } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { api } from '../api/client'
import type { ProjectResponse } from '../types/api'
import { DeleteDialog } from './SaveDialogs'
import './project.css'

type Props = { currentId?: string; onCanvas: (p: ProjectResponse) => void; onDesign: (p: ProjectResponse) => void; onNew: () => void; onDeleted: (p: ProjectResponse) => void }

const when = (iso: string) => new Date(iso).toLocaleString(undefined, { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })

export function MyProjects({ currentId, onCanvas, onDesign, onNew, onDeleted }: Props) {
  const [projects, setProjects] = useState<ProjectResponse[] | null>(null)
  const [error, setError] = useState('')
  const [query, setQuery] = useState('')
  const [target, setTarget] = useState<ProjectResponse | null>(null)
  const [deleting, setDeleting] = useState(false)
  const [problem, setProblem] = useState('')

  const remove = async (p: ProjectResponse) => {
    setDeleting(true)
    setProblem('')
    try {
      // Already gone (deleted in another tab) is the result that was wanted.
      await api.deleteProject(p.id).catch((e: unknown) => { if (!(e instanceof Error && e.message.startsWith('API 404'))) throw e })
      setProjects(list => (list ?? []).filter(x => x.id !== p.id))
      setTarget(null)
      onDeleted(p)
    } catch {
      setProblem('The project could not be deleted. Check that the server is running and try again.')
    } finally {
      setDeleting(false)
    }
  }

  const load = useCallback(() => {
    setError('')
    api.listAllProjects().then(
      list => setProjects(list.sort((a, b) => b.updated_at.localeCompare(a.updated_at))),
      () => setError('Your projects could not be loaded. Check that the server is running.'),
    )
  }, [])
  useEffect(load, [load])

  const term = query.trim().toLowerCase()
  const shown = (projects ?? []).filter(p => `${p.name} ${p.description ?? ''}`.toLowerCase().includes(term))
  return <main className="projects-page">
    <div className="projects-head"><div><h1>My projects</h1><p>Canvases you saved and designs you generated.</p></div>
      <button className="button button-primary" onClick={onNew}><Plus size={16}/> New canvas</button></div>
    {projects && projects.length > 0 && <label className="search-box projects-search"><Search size={15}/><input value={query} onChange={e => setQuery(e.target.value)} placeholder={`Search ${projects.length} projects`} aria-label="Search projects"/></label>}
    {error && <div className="projects-note" role="alert">{error} <button className="button button-secondary button-small" onClick={load}>Try again</button></div>}
    {!projects && !error && <div className="projects-note">Loading your projects…</div>}
    {projects?.length === 0 && <div className="projects-note">Nothing saved yet. Open a canvas, build something, and press Save.</div>}
    {projects && projects.length > 0 && shown.length === 0 && <div className="projects-note">No project matches “{query}”.</div>}
    <ul className="projects-grid">{shown.map(p => <li key={p.id} className="project-card">
      <h2><FolderOpen size={16}/> <span title={p.name}>{p.name}</span>{p.id === currentId && <small>Open now</small>}</h2>
      {p.description && <p>{p.description}</p>}
      <div className="project-meta">{[p.has_canvas && 'Saved canvas', p.versions_count > 0 && `${p.versions_count} design version${p.versions_count > 1 ? 's' : ''}`, !p.has_canvas && !p.versions_count && 'No design yet'].filter(Boolean).join(' · ')}<br/>Updated {when(p.updated_at)}</div>
      <div className="project-actions">
        {(p.has_canvas || p.versions_count > 0) && <button className="button button-primary button-small" onClick={() => onCanvas(p)}><SquareDashedMousePointer size={14}/> Open canvas</button>}
        {p.versions_count > 0 && <button className="button button-secondary button-small" onClick={() => onDesign(p)}><Boxes size={14}/> View design</button>}
        <button className="button button-secondary button-small project-delete" aria-label={`Delete ${p.name}`} onClick={() => { setProblem(''); setTarget(p) }}><Trash2 size={14}/> Delete</button>
      </div>
    </li>)}</ul>
    {target && <DeleteDialog name={target.name} updated={when(target.updated_at)} contents={[target.has_canvas && 'saved canvas', target.versions_count > 0 && `${target.versions_count} design version${target.versions_count > 1 ? 's' : ''}`].filter(Boolean).join(' and ')} open={target.id === currentId} busy={deleting} error={problem} onCancel={() => setTarget(null)} onDelete={() => void remove(target)}/>}
  </main>
}
