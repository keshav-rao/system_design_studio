import { ArrowLeft, KeyRound, LoaderCircle, Lock, Mail, UserCheck, UserPlus } from 'lucide-react'
import { type FormEvent, useEffect, useState } from 'react'
import { api } from '../api/client'
import type { AuthProvidersResponse, UserResponse } from '../types/api'

type AuthMode = 'login' | 'signup'

type Props = {
  mode: AuthMode
  targetLabel: string
  user: UserResponse | null
  onAuthenticated: (user: UserResponse) => void
  onSwitchMode: (mode: AuthMode) => void
  onBack: () => void
}

export function AuthGate({ mode, targetLabel, user, onAuthenticated, onSwitchMode, onBack }: Props) {
  const [providers, setProviders] = useState<AuthProvidersResponse | null>(null)
  const [identifier, setIdentifier] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [email, setEmail] = useState('')
  const [signupUsername, setSignupUsername] = useState('')
  const [displayName, setDisplayName] = useState('')
  const [magicOpen, setMagicOpen] = useState(false)
  const [magicToken, setMagicToken] = useState('')
  const [magicSent, setMagicSent] = useState(false)
  const [devTokenHint, setDevTokenHint] = useState<string | null>(null)
  const [claimUsername, setClaimUsername] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    api.getAuthProviders().then(setProviders, () => undefined)
  }, [])

  useEffect(() => {
    setError('')
    setMagicOpen(false)
    setMagicSent(false)
  }, [mode])

  const submitLogin = async (e: FormEvent) => {
    e.preventDefault()
    if (identifier.trim().length < 3 || !password) {
      setError('Enter your email or username and your password.')
      return
    }
    setBusy(true)
    setError('')
    try {
      const session = await api.login({ identifier: identifier.trim(), password })
      onAuthenticated(session.user)
    } catch (err) {
      setError(err instanceof Error ? err.message.replace(/^API \d+:\s*/, '') : 'Sign in failed.')
    } finally {
      setBusy(false)
    }
  }

  const submitSignup = async (e: FormEvent) => {
    e.preventDefault()
    if (!email.trim().includes('@')) {
      setError('Enter a valid email address.')
      return
    }
    if (signupUsername.trim().length < 3) {
      setError('Username must be at least 3 characters.')
      return
    }
    if (password.length < 8) {
      setError('Password must be at least 8 characters.')
      return
    }
    if (password !== confirmPassword) {
      setError('Passwords do not match.')
      return
    }
    setBusy(true)
    setError('')
    try {
      const session = await api.signup({
        email: email.trim(),
        username: signupUsername.trim(),
        password,
        display_name: displayName.trim() || undefined,
      })
      onAuthenticated(session.user)
    } catch (err) {
      setError(err instanceof Error ? err.message.replace(/^API \d+:\s*/, '') : 'Could not create account.')
    } finally {
      setBusy(false)
    }
  }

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
    } catch (err) {
      setError(err instanceof Error ? err.message.replace(/^API \d+:\s*/, '') : 'Could not send magic link.')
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
    } catch (err) {
      setError(err instanceof Error ? err.message.replace(/^API \d+:\s*/, '') : 'Invalid or expired magic link.')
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
    } catch (err) {
      setError(err instanceof Error ? err.message.replace(/^API \d+:\s*/, '') : 'Dev sign-in unavailable.')
    } finally {
      setBusy(false)
    }
  }

  const saveUsername = async () => {
    setBusy(true)
    setError('')
    try {
      const updated = await api.setUsername(claimUsername.trim())
      onAuthenticated(updated)
    } catch (err) {
      setError(err instanceof Error ? err.message.replace(/^API \d+:\s*/, '') : 'Could not claim username.')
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
                value={claimUsername}
                onChange={e => setClaimUsername(e.target.value)}
                placeholder="e.g. keshav_rao"
              />
            </label>
            {error && <div className="discovery-error">{error}</div>}
            <button className="button button-primary discovery-next" disabled={busy || claimUsername.trim().length < 3} onClick={() => void saveUsername()}>
              {busy ? <LoaderCircle className="spin" size={16} /> : <>Save username &amp; continue</>}
            </button>
          </div>
        </section>
      </main>
    )
  }

  const isSignup = mode === 'signup'

  return (
    <main className="discovery-page">
      <header className="discovery-top">
        <button className="text-action" onClick={onBack}><ArrowLeft size={16} /> Home</button>
        <span>SYSTEM DESIGN STUDIO <i /> {isSignup ? 'CREATE ACCOUNT' : 'SIGN IN'}</span>
        <span>{isSignup ? '/SIGNUP' : '/LOGIN'}</span>
      </header>
      <section className="discovery-card">
        <div className="discovery-inner">
          <div className="discovery-icon">{isSignup ? <UserPlus size={20} /> : <Lock size={20} />}</div>
          <h1>{isSignup ? 'Create your account' : 'Welcome back'}</h1>
          <p className="discovery-lead">
            {isSignup
              ? 'Sign up to sketch systems, run Senior Architect discovery, and save private or public designs.'
              : `Sign in before ${targetLabel}. Your projects and canvases stay linked to your account.`}
          </p>

          <div className="auth-mode-tabs" role="tablist" aria-label="Authentication mode">
            <button type="button" role="tab" aria-selected={!isSignup} className={!isSignup ? 'active' : ''} onClick={() => onSwitchMode('login')}>
              Log in
            </button>
            <button type="button" role="tab" aria-selected={isSignup} className={isSignup ? 'active' : ''} onClick={() => onSwitchMode('signup')}>
              Sign up
            </button>
          </div>

          {isSignup ? (
            <form onSubmit={e => void submitSignup(e)} noValidate>
              <label className="discovery-label">
                FULL NAME (OPTIONAL)
                <input value={displayName} onChange={e => setDisplayName(e.target.value)} placeholder="e.g. Keshav Rao" autoComplete="name" />
              </label>
              <label className="discovery-label">
                UNIQUE USERNAME
                <input value={signupUsername} onChange={e => setSignupUsername(e.target.value)} placeholder="e.g. keshav_rao" autoComplete="username" required />
              </label>
              <label className="discovery-label">
                EMAIL ADDRESS
                <input type="email" value={email} onChange={e => setEmail(e.target.value)} placeholder="you@example.com" autoComplete="email" required />
              </label>
              <label className="discovery-label">
                PASSWORD
                <input type="password" value={password} onChange={e => setPassword(e.target.value)} placeholder="At least 8 characters" autoComplete="new-password" required />
              </label>
              <label className="discovery-label">
                CONFIRM PASSWORD
                <input type="password" value={confirmPassword} onChange={e => setConfirmPassword(e.target.value)} placeholder="Repeat password" autoComplete="new-password" required />
              </label>
              {error && <div className="discovery-error">{error}</div>}
              <button type="submit" className="button button-primary discovery-next" style={{ width: '100%', marginTop: 18 }} disabled={busy}>
                {busy ? <LoaderCircle className="spin" size={16} /> : <><UserPlus size={15} /> Create account</>}
              </button>
              <p className="discovery-hint" style={{ textAlign: 'center', marginTop: 14 }}>
                Already have an account?{' '}
                <button type="button" className="text-action" style={{ display: 'inline', padding: 0 }} onClick={() => onSwitchMode('login')}>
                  Log in
                </button>
              </p>
            </form>
          ) : (
            <form onSubmit={e => void submitLogin(e)} noValidate>
              <label className="discovery-label">
                EMAIL OR USERNAME
                <input value={identifier} onChange={e => setIdentifier(e.target.value)} placeholder="you@example.com or @username" autoComplete="username" required />
              </label>
              {!magicOpen && (
                <>
                  <label className="discovery-label">
                    PASSWORD
                    <input type="password" value={password} onChange={e => setPassword(e.target.value)} placeholder="Enter your password" autoComplete="current-password" required />
                  </label>
                  {error && <div className="discovery-error">{error}</div>}
                  <button type="submit" className="button button-primary discovery-next" style={{ width: '100%', marginTop: 18 }} disabled={busy}>
                    {busy ? <LoaderCircle className="spin" size={16} /> : <><Lock size={15} /> Log in</>}
                  </button>
                </>
              )}

              {magicOpen && (
                <div style={{ display: 'grid', gap: 10, marginTop: 10 }}>
                  {!magicSent ? (
                    <button type="button" className="button button-secondary" disabled={busy} onClick={() => void requestMagic()}>
                      {busy ? <LoaderCircle className="spin" size={15} /> : <Mail size={15} />} Send magic link
                    </button>
                  ) : (
                    <>
                      <label className="discovery-label">
                        MAGIC LINK TOKEN {devTokenHint ? '(DEV PREVIEW PRE-FILLED)' : ''}
                        <input value={magicToken} onChange={e => setMagicToken(e.target.value)} placeholder="Paste verification token" />
                      </label>
                      <button type="button" className="button button-primary" disabled={busy} onClick={() => void verifyMagic()}>
                        {busy ? <LoaderCircle className="spin" size={15} /> : <UserCheck size={15} />} Verify &amp; continue
                      </button>
                    </>
                  )}
                  {error && <div className="discovery-error">{error}</div>}
                </div>
              )}

              <p className="discovery-hint" style={{ textAlign: 'center', marginTop: 14 }}>
                New here?{' '}
                <button type="button" className="text-action" style={{ display: 'inline', padding: 0 }} onClick={() => onSwitchMode('signup')}>
                  Create an account
                </button>
                {' · '}
                <button type="button" className="text-action" style={{ display: 'inline', padding: 0 }} onClick={() => { setMagicOpen(v => !v); setError('') }}>
                  {magicOpen ? 'Use password instead' : 'Use magic link'}
                </button>
              </p>
            </form>
          )}

          <div style={{ marginTop: 18, paddingTop: 16, borderTop: '1px solid rgba(148,163,184,0.2)', display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between' }}>
            <a
              className="button button-secondary button-small"
              href={api.oauthLoginUrl('github')}
              aria-disabled={providers ? !providers.github : false}
              onClick={e => {
                if (providers && !providers.github) {
                  e.preventDefault()
                  setError('GitHub OAuth keys are not configured on this server yet.')
                }
              }}
            >
              <KeyRound size={14} /> GitHub
            </a>
            {providers?.dev_bypass && (
              <button type="button" className="text-action" disabled={busy} onClick={() => void devSignIn()}>
                Continue as Local Dev Architect (@local-dev) →
              </button>
            )}
          </div>
        </div>
      </section>
    </main>
  )
}
