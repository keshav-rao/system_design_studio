import { LoaderCircle, Share2, Trash2, UserPlus, X } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { api } from '../api/client'
import type { ProjectShareResponse } from '../types/api'

type Props = {
  projectId: string
  projectName: string
  onClose: () => void
}

export function ShareModal({ projectId, projectName, onClose }: Props) {
  const [identifier, setIdentifier] = useState('')
  const [role, setRole] = useState<'editor' | 'viewer'>('editor')
  const [shares, setShares] = useState<ProjectShareResponse[]>([])
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const load = useCallback(() => {
    setLoading(true)
    api.listProjectShares(projectId).then(
      rows => {
        setShares(rows)
        setLoading(false)
      },
      e => {
        setError(e instanceof Error ? e.message.replace(/^API \d+:\s*/, '') : 'Could not load collaborators.')
        setLoading(false)
      },
    )
  }, [projectId])

  useEffect(load, [load])

  const invite = async () => {
    if (identifier.trim().length < 3) {
      setError('Enter a friend’s unique username or email address.')
      return
    }
    setBusy(true)
    setError('')
    try {
      const share = await api.shareProject(projectId, identifier.trim(), role)
      setShares(prev => [...prev.filter(s => s.user_id !== share.user_id), share])
      setIdentifier('')
    } catch (e) {
      setError(e instanceof Error ? e.message.replace(/^API \d+:\s*/, '') : 'Could not share project.')
    } finally {
      setBusy(false)
    }
  }

  const revoke = async (userId: string) => {
    setBusy(true)
    setError('')
    try {
      await api.revokeProjectShare(projectId, userId)
      setShares(prev => prev.filter(s => s.user_id !== userId))
    } catch (e) {
      setError(e instanceof Error ? e.message.replace(/^API \d+:\s*/, '') : 'Could not revoke access.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="modal-backdrop" onClick={onClose} onKeyDown={e => { if (e.key === 'Escape') onClose() }}>
      <div className="agent-dialog" role="dialog" aria-modal="true" aria-label="Share project" onClick={e => e.stopPropagation()} style={{ maxWidth: 520 }}>
        <button className="modal-close" autoFocus aria-label="Close" onClick={onClose}><X size={17} /></button>
        <h2 style={{ display: 'flex', alignItems: 'center', gap: 8 }}><Share2 size={18} /> Share “{projectName}”</h2>
        <p style={{ opacity: 0.78, marginBottom: 14 }}>Invite friends by their unique <code>@username</code> or email address.</p>

        <div style={{ display: 'flex', gap: 8, marginBottom: 12 }}>
          <input
            value={identifier}
            onChange={e => setIdentifier(e.target.value)}
            placeholder="@friend_username or friend@email.com"
            style={{ flex: 1, padding: '8px 10px', borderRadius: 8, border: '1px solid rgba(148,163,184,0.35)', background: 'transparent', color: 'inherit' }}
          />
          <select
            value={role}
            onChange={e => setRole(e.target.value as 'editor' | 'viewer')}
            aria-label="Permission role"
            style={{ padding: '8px 10px', borderRadius: 8, border: '1px solid rgba(148,163,184,0.35)', background: 'transparent', color: 'inherit' }}
          >
            <option value="editor">Editor</option>
            <option value="viewer">Viewer</option>
          </select>
          <button className="button button-primary button-small" disabled={busy} onClick={() => void invite()}>
            {busy ? <LoaderCircle className="spin" size={14} /> : <UserPlus size={14} />} Share
          </button>
        </div>

        {error && <div className="discovery-error" style={{ marginBottom: 12 }}>{error}</div>}

        <div style={{ display: 'grid', gap: 8 }}>
          {loading ? (
            <div style={{ opacity: 0.7 }}>Loading collaborators…</div>
          ) : shares.length === 0 ? (
            <div style={{ opacity: 0.7 }}>Not shared with anyone yet.</div>
          ) : (
            shares.map(s => (
              <div key={s.id} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '8px 10px', borderRadius: 8, border: '1px solid rgba(148,163,184,0.2)' }}>
                <div>
                  <strong>{s.username ? `@${s.username}` : s.email}</strong>
                  <div style={{ fontSize: 12, opacity: 0.72 }}>{s.email} · {s.role}</div>
                </div>
                <button className="icon-button" title="Revoke access" aria-label={`Revoke ${s.username ?? s.email}`} disabled={busy} onClick={() => void revoke(s.user_id)}>
                  <Trash2 size={15} />
                </button>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  )
}
