import { ArrowLeft, KeyRound, LoaderCircle, Lock, Mail, UserCheck } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api } from '../api/client'
import type { AuthProvidersResponse, UserResponse } from '../types/api'

type Props = {
  targetLabel: string
  user: UserResponse | null
  onAuthenticated: (user: UserResponse) => void
  onBack: () => void
}

export function AuthGate({ targetLabel, user, onAuthenticated, onBack }: Props) {
  const [providers, setProviders] = useState<AuthProvidersResponse | null>(null)
  const [identifier, setIdentifier] = useState('')
  const [magicToken, setMagicToken] = useState('')
  const [magicSent, setMagicSent] = useState(false)
  const [devTokenHint, setDevTokenHint] = useState<string | null>(null)
  const [username, setUsername] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    api.getAuthProviders().then(setProviders, () => undefined)
  }, [])

  const requestMagic = async () => {
    if (identifier.trim().length < 3) {
      setError('Enter your email address or unique username.')
      return
    }
    setBusy(true)
    setError('')
    try {
      const res = await api.requestMagicLink(identifier.trim())
      setMagicSent(true)
      if (res.dev_magic_token) {
        setDevTokenHint(res.dev_magic_token)
        setMagicToken(res.dev_magic_token)
      }
    } catch (e) {
      setError(e instanceof Error ? e.message.replace(/^API \d+:\s*/, '') : 'Could not send magic link.')
    } finally {
      setBusy(false)
    }
  }

  const verifyMagic = async () => {
    if (magicToken.trim().length < 16) {
      setError('Paste the magic-link token to sign in.')
      return
    }
    setBusy(true)
    setError('')
    try {
      const session = await api.verifyMagicLink(magicToken.trim())
      onAuthenticated(session.user)
    } catch (e) {
      setError(e instanceof Error ? e.message.replace(/^API \d+:\s*/, '') : 'Invalid or expired magic link.')
    } finally {
      setBusy(false)
    }
  }

  const devSignIn = async () => {
    setBusy(true)
    setError('')
    try {
      const session = await api.devLogin()
      onAuthenticated(session.user)
    } catch (e) {
      setError(e instanceof Error ? e.message.replace(/^API \d+:\s*/, '') : 'Dev sign-in unavailable.')
    } finally {
      setBusy(false)
    }
  }

  const saveUsername = async () => {
    setBusy(true)
    setError('')
    try {
      const updated = await api.setUsername(username.trim())
      onAuthenticated(updated)
    } catch (e) {
      setError(e instanceof Error ? e.message.replace(/^API \d+:\s*/, '') : 'Could not claim username.')
    } finally {
      setBusy(false)
    }
  }

  if (user && user.needs_username) {
    return (
      <main className="discovery-page">
        <header className="discovery-top">
          <button className="text-action" onClick={onBack}><ArrowLeft size={16} /> Back</button>
          <span>SYSTEM DESIGN STUDIO <i /> CLAIM UNIQUE USERNAME</span>
          <span>{user.email}</span>
        </header>
        <section className="discovery-card">
          <div className="discovery-inner">
            <div className="discovery-icon"><UserCheck size={20} /></div>
            <h1>Pick your unique username</h1>
            <p className="discovery-lead">Friends can share architectures with you using your unique <code>@username</code>.</p>
            <label className="discovery-label">
              USERNAME
              <input
                value={username}
                onChange={e => setUsername(e.target.value)}
                placeholder="e.g. keshav_rao"
              />
            </label>
            {error && <div className="discovery-error">{error}</div>}
            <button className="button button-primary discovery-next" disabled={busy || username.trim().length < 3} onClick={() => void saveUsername()}>
              {busy ? <LoaderCircle className="spin" size={16} /> : <>Save username &amp; continue</>}
            </button>
          </div>
        </section>
      </main>
    )
  }

  return (
    <main className="discovery-page">
      <header className="discovery-top">
        <button className="text-action" onClick={onBack}><ArrowLeft size={16} /> Back</button>
        <span>SYSTEM DESIGN STUDIO <i /> SIGN IN REQUIRED</span>
        <span>SIGN IN · MAGIC LINK</span>
      </header>
      <section className="discovery-card">
        <div className="discovery-inner">
          <div className="discovery-icon"><Lock size={20} /></div>
          <h1>Sign in before {targetLabel}</h1>
          <p className="discovery-lead">Your projects, saved canvases, and shared designs are tied to your private account and unique username.</p>

          <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginBottom: 18 }}>
            <a
              className="button button-primary"
              href={api.oauthLoginUrl('github')}
              aria-disabled={providers ? !providers.github : false}
              onClick={e => {
                if (providers && !providers.github) {
                  e.preventDefault()
                  setError('GitHub OAuth keys are not configured on this server yet. Use Magic Link or Local Dev Sign-In below.')
                }
              }}
            >
              <KeyRound size={15} /> Continue with GitHub
            </a>
          </div>

          <label className="discovery-label">
            SIGN IN WITH MAGIC LINK (EMAIL OR USERNAME)
            <input
              value={identifier}
              onChange={e => setIdentifier(e.target.value)}
              placeholder="you@example.com or @username"
            />
          </label>
          {!magicSent ? (
            <button className="button button-secondary" disabled={busy} onClick={() => void requestMagic()}>
              {busy ? <LoaderCircle className="spin" size={15} /> : <Mail size={15} />} Send magic link
            </button>
          ) : (
            <div style={{ display: 'grid', gap: 10, marginTop: 8 }}>
              <label className="discovery-label">
                MAGIC LINK TOKEN {devTokenHint ? '(DEV PREVIEW PRE-FILLED)' : ''}
                <input
                  value={magicToken}
                  onChange={e => setMagicToken(e.target.value)}
                  placeholder="Paste verification token"
                />
              </label>
              <button className="button button-primary" disabled={busy} onClick={() => void verifyMagic()}>
                {busy ? <LoaderCircle className="spin" size={15} /> : <UserCheck size={15} />} Verify &amp; continue
              </button>
            </div>
          )}

          {providers?.dev_bypass && (
            <div style={{ marginTop: 18, paddingTop: 14, borderTop: '1px solid rgba(148,163,184,0.2)' }}>
              <button className="text-action" disabled={busy} onClick={() => void devSignIn()}>
                Continue as Local Dev Architect (@local-dev) →
              </button>
            </div>
          )}

          {error && <div className="discovery-error" style={{ marginTop: 12 }}>{error}</div>}
        </div>
      </section>
    </main>
  )
}
