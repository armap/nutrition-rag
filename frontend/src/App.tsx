import { useCallback, useEffect, useState, type FormEvent } from 'react'
import {
  api,
  ApiError,
  clearToken,
  getToken,
  setUnauthorizedHandler,
  type ChatResponse,
  type Citation,
  type EvidenceKind,
  type User,
  type WorkspaceMembership,
  type WorkspaceUsage,
} from './api'
import './App.css'
import { UI_MODE_STORAGE_KEY } from './uiMode.ts'

type ChatMessage = {
  id: string
  role: 'user' | 'assistant'
  content: string
  citations?: Citation[]
  evidenceKinds?: EvidenceKind[]
  error?: boolean
}

const PREDEFINED_QUESTIONS = [
  'Quina proteïna he de menjar al dia?',
  'Quins greixos són més saludables i quins cal evitar?',
  'Com fermento el kefir de llet de forma òptima?',
  'Quins carbohidrats és millor evitar?',
]

const DISCLAIMER =
  ''

export const WORKSPACE_STORAGE_KEY = 'nutrition_rag_workspace_id'

function evidenceLabel(kind: EvidenceKind): string {
  switch (kind) {
    case 'framework':
      return 'Marc propi'
    case 'pubmed':
      return 'PubMed'
    case 'expert_opinion':
      return 'Opinió experta'
    case 'social_media':
      return 'Xarxes socials'
  }
}

/** Only allow http(s) links in citations, never javascript:/data: URLs. */
function safeCitationUrl(url?: string | null): string | null {
  if (!url) return null
  try {
    const parsed = new URL(url)
    return parsed.protocol === 'http:' || parsed.protocol === 'https:' ? parsed.href : null
  } catch {
    return null
  }
}

function makeId(): string {
  return `${Date.now()}-${Math.random().toString(16).slice(2)}`
}

function getStoredWorkspaceId(): string | null {
  try {
    return window.localStorage.getItem(WORKSPACE_STORAGE_KEY)
  } catch {
    return null
  }
}

function setStoredWorkspaceId(id: string): void {
  try {
    window.localStorage.setItem(WORKSPACE_STORAGE_KEY, id)
  } catch {
    // Ignore storage failures.
  }
}

function clearStoredWorkspaceId(): void {
  try {
    window.localStorage.removeItem(WORKSPACE_STORAGE_KEY)
  } catch {
    // Ignore storage failures.
  }
}

function selectWorkspace(
  workspaces: WorkspaceMembership[],
  preferredId: string | null,
): string | null {
  return (
    workspaces.find((w) => w.id === preferredId)?.id ?? workspaces[0]?.id ?? null
  )
}

async function loadSessionData(): Promise<{
  user: User
  workspaces: WorkspaceMembership[]
  activeId: string | null
}> {
  const data = await api.getMe()
  return {
    user: data.user,
    workspaces: data.workspaces,
    activeId: selectWorkspace(data.workspaces, getStoredWorkspaceId()),
  }
}

function OptimalToggle({ onSwitch }: { onSwitch?: () => void }) {
  function handleClick() {
    if (onSwitch) {
      onSwitch()
      return
    }
    try {
      window.localStorage.setItem(UI_MODE_STORAGE_KEY, 'optimal')
    } catch {
      // Ignore storage failures.
    }
    window.location.href = './?ui=optimal'
  }

  return (
    <div className="ui-toggle-bar" role="region" aria-label="Canvi d'interfície">
      <button type="button" className="ui-toggle-btn" onClick={handleClick}>
        ← Canvia a Optimal Nutrition
      </button>
    </div>
  )
}

type AuthScreenProps = {
  initialMode?: 'login' | 'register'
  onAuthenticated: (user: User, workspaces: WorkspaceMembership[], activeWorkspaceId: string | null) => void
  onGuest: () => Promise<void>
  onSwitchToOptimal?: () => void
}

function AuthScreen({ initialMode = 'login', onAuthenticated, onGuest, onSwitchToOptimal }: AuthScreenProps) {
  const [mode, setMode] = useState<'login' | 'register'>(initialMode)
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [displayName, setDisplayName] = useState('')
  const [workspaceName, setWorkspaceName] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [guestSubmitting, setGuestSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  function switchMode(next: 'login' | 'register') {
    setMode(next)
    setError(null)
  }

  async function handleGuest() {
    setError(null)
    setGuestSubmitting(true)
    try {
      await onGuest()
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : "No s'ha pogut iniciar el mode convidat. Torna-ho a provar.",
      )
    } finally {
      setGuestSubmitting(false)
    }
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    setError(null)

    const normalizedEmail = email.trim().toLowerCase()
    if (!normalizedEmail) {
      setError('Introdueix el teu correu electrònic.')
      return
    }
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(normalizedEmail)) {
      setError('Introdueix un correu electrònic vàlid.')
      return
    }
    if (mode === 'register' && password.length < 8) {
      setError('La contrasenya ha de tenir almenys 8 caràcters.')
      return
    }
    if (!password) {
      setError('Introdueix la teva contrasenya.')
      return
    }
    if (mode === 'register' && !displayName.trim()) {
      setError('Introdueix el teu nom visible.')
      return
    }
    if (mode === 'register' && !workspaceName.trim()) {
      setError("Introdueix el nom de l'espai de treball.")
      return
    }

    setSubmitting(true)
    try {
      if (mode === 'register') {
        const data = await api.register({
          email: normalizedEmail,
          password,
          display_name: displayName.trim(),
          workspace_name: workspaceName.trim(),
        })
        onAuthenticated(data.user, [{ ...data.workspace, role: 'owner' }], data.workspace.id)
      } else {
        const data = await api.login({ email: normalizedEmail, password })
        const activeId = selectWorkspace(data.workspaces, getStoredWorkspaceId())
        if (activeId) setStoredWorkspaceId(activeId)
        onAuthenticated(data.user, data.workspaces, activeId)
      }
    } catch (err) {
      if (err instanceof ApiError && err.isUnauthorized) {
        clearToken()
        setError('Correu electrònic o contrasenya incorrectes.')
      } else if (err instanceof ApiError && err.status === 409) {
        setError('Ja existeix un compte amb aquest correu electrònic.')
      } else if (err instanceof ApiError) {
        setError(err.detail)
      } else {
        setError(
          err instanceof TypeError
            ? "No s'ha pogut connectar amb l'API. Comprova que el servidor estigui en marxa al port 8000."
            : "S'ha produït un error inesperat. Torna-ho a provar.",
        )
      }
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <main className="app auth-app">
      <section className="auth-card" aria-label={mode === 'login' ? 'Inici de sessió' : 'Registre'}>
        <p className="eyebrow">Research-grounded nutrition</p>
        <h1 className="auth-title">Nutrition Research Assistant</h1>
        <p className="subtitle">
          Respostes basades en el marc nutricional del propietari i recerca externa citada.
        </p>

        <OptimalToggle onSwitch={onSwitchToOptimal} />

        <div className="guest-entry">
          <button
            type="button"
            className="primary auth-submit"
            onClick={() => void handleGuest()}
            disabled={guestSubmitting || submitting}
          >
            {guestSubmitting ? 'Preparant el mode convidat...' : 'Continua com a convidat'}
          </button>
          <p className="guest-note">
            sense registre · 10 preguntes al mes compartides · sense historial privat
          </p>
        </div>

        <div className="auth-divider">o crea un compte per al teu espai privat</div>

        <div className="auth-tabs" role="tablist" aria-label="Mode d'accés">
          <button
            type="button"
            role="tab"
            aria-selected={mode === 'login'}
            className={`auth-tab ${mode === 'login' ? 'active' : ''}`}
            onClick={() => switchMode('login')}
          >
            Inicia la sessió
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mode === 'register'}
            className={`auth-tab ${mode === 'register' ? 'active' : ''}`}
            onClick={() => switchMode('register')}
          >
            Crea un compte
          </button>
        </div>

        <form className="auth-form" onSubmit={(e) => void handleSubmit(e)} noValidate>
          <label className="field">
            <span>Correu electrònic</span>
            <input
              className="input"
              type="email"
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
            />
          </label>

          <label className="field">
            <span>Contrasenya{mode === 'register' ? ' (mínim 8 caràcters)' : ''}</span>
            <input
              className="input"
              type="password"
              autoComplete={mode === 'register' ? 'new-password' : 'current-password'}
              minLength={mode === 'register' ? 8 : undefined}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
          </label>

          {mode === 'register' && (
            <>
              <label className="field">
                <span>Nom visible</span>
                <input
                  className="input"
                  type="text"
                  autoComplete="name"
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
                  required
                />
              </label>
              <label className="field">
                <span>Nom de l'espai de treball</span>
                <input
                  className="input"
                  type="text"
                  value={workspaceName}
                  onChange={(e) => setWorkspaceName(e.target.value)}
                  required
                />
              </label>
            </>
          )}

          {error && (
            <p className="form-error" role="alert">
              {error}
            </p>
          )}

          <button type="submit" className="primary auth-submit" disabled={submitting}>
            {submitting
              ? 'Processant...'
              : mode === 'login'
                ? 'Inicia la sessió'
                : 'Crea el compte i l’espai'}
          </button>
        </form>
        <p className="disclaimer">{DISCLAIMER}</p>
      </section>
    </main>
  )
}

function App({ onSwitchToOptimal }: { onSwitchToOptimal?: () => void } = {}) {
  const [user, setUser] = useState<User | null>(null)
  const [workspaces, setWorkspaces] = useState<WorkspaceMembership[]>([])
  const [activeWorkspaceId, setActiveWorkspaceId] = useState<string | null>(null)
  const [authLoading, setAuthLoading] = useState(() => Boolean(getToken()))
  const [authError, setAuthError] = useState<string | null>(null)
  const [authMode, setAuthMode] = useState<'login' | 'register'>('login')
  const [usage, setUsage] = useState<WorkspaceUsage | null>(null)
  const [usageError, setUsageError] = useState<string | null>(null)

  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [input, setInput] = useState('')
  const [conversationId, setConversationId] = useState<string | null>(null)
  const [sending, setSending] = useState(false)
  const [quotaError, setQuotaError] = useState<string | null>(null)

  const resetSession = useCallback(() => {
    clearToken()
    clearStoredWorkspaceId()
    setUser(null)
    setWorkspaces([])
    setActiveWorkspaceId(null)
    setUsage(null)
    setUsageError(null)
    setMessages([])
    setConversationId(null)
    setQuotaError(null)
    setAuthError(null)
    setInput('')
    setSending(false)
    setAuthLoading(false)
  }, [])

  useEffect(() => {
    setUnauthorizedHandler(resetSession)
    return () => setUnauthorizedHandler(null)
  }, [resetSession])

  const applySessionResult = useCallback(
    (result: Awaited<ReturnType<typeof loadSessionData>>) => {
      if (result.activeId) setStoredWorkspaceId(result.activeId)
      setUser(result.user)
      setWorkspaces(result.workspaces)
      setActiveWorkspaceId(result.activeId)
      setAuthError(null)
      setAuthLoading(false)
    },
    [],
  )

  const handleSessionFailure = useCallback(
    (err: unknown) => {
      if (err instanceof ApiError && err.isUnauthorized) {
        resetSession()
      } else {
        setAuthError(
          err instanceof TypeError
            ? "No s'ha pogut connectar amb l'API. Comprova que el servidor estigui en marxa al port 8000."
            : "No s'ha pogut carregar la sessió. Torna-ho a provar.",
        )
      }
      setAuthLoading(false)
    },
    [resetSession],
  )

  useEffect(() => {
    if (!getToken()) return
    let cancelled = false
    void loadSessionData().then(
      (result) => {
        if (!cancelled) applySessionResult(result)
      },
      (err: unknown) => {
        if (!cancelled) handleSessionFailure(err)
      },
    )
    return () => {
      cancelled = true
    }
  }, [applySessionResult, handleSessionFailure])

  function retrySession() {
    setAuthLoading(true)
    setAuthError(null)
    void loadSessionData().then(applySessionResult, handleSessionFailure)
  }

  useEffect(() => {
    if (!activeWorkspaceId) return
    let cancelled = false
    api
      .getWorkspaceUsage(activeWorkspaceId)
      .then((data) => {
        if (!cancelled) {
          setUsage(data)
          setUsageError(null)
        }
      })
      .catch((err: unknown) => {
        if (cancelled) return
        if (err instanceof ApiError && err.isUnauthorized) return
        setUsage(null)
        setUsageError("No s'ha pogut carregar l'ús de l'espai de treball.")
      })
    return () => {
      cancelled = true
    }
  }, [activeWorkspaceId])

  const loadUsage = useCallback(() => {
    if (!activeWorkspaceId) return
    api
      .getWorkspaceUsage(activeWorkspaceId)
      .then((data) => {
        setUsage(data)
        setUsageError(null)
      })
      .catch((err: unknown) => {
        if (err instanceof ApiError && err.isUnauthorized) return
        setUsageError("No s'ha pogut carregar l'ús de l'espai de treball.")
      })
  }, [activeWorkspaceId])

  async function handleGuest() {
    const data = await api.guestSession()
    const activeId = selectWorkspace(data.workspaces, getStoredWorkspaceId())
    handleAuthenticated(data.user, data.workspaces, activeId)
  }

  function handleAuthenticated(
    nextUser: User,
    nextWorkspaces: WorkspaceMembership[],
    nextActiveWorkspaceId: string | null,
  ) {
    if (nextActiveWorkspaceId) setStoredWorkspaceId(nextActiveWorkspaceId)
    setUser(nextUser)
    setWorkspaces(nextWorkspaces)
    setActiveWorkspaceId(nextActiveWorkspaceId)
    setMessages([])
    setConversationId(null)
    setInput('')
    setQuotaError(null)
    setAuthError(null)
    setAuthLoading(false)
  }

  async function handleLogout() {
    try {
      await api.logout()
    } catch {
      // Clear local session even if the server call fails.
    } finally {
      setAuthMode('login')
      resetSession()
    }
  }

  function handleUpgradeToAccount() {
    setAuthMode('register')
    resetSession()
  }

  function handleWorkspaceChange(id: string) {
    if (id === activeWorkspaceId) return
    setActiveWorkspaceId(id)
    setStoredWorkspaceId(id)
    setMessages([])
    setConversationId(null)
    setQuotaError(null)
    setInput('')
    setUsage(null)
    setUsageError(null)
  }

  async function sendQuestion(question: string) {
    const trimmed = question.trim()
    if (!trimmed || sending || !user || !activeWorkspaceId) return

    const userMessage: ChatMessage = { id: makeId(), role: 'user', content: trimmed }
    setMessages((prev) => [...prev, userMessage])
    setInput('')
    setSending(true)
    setQuotaError(null)

    try {
      const data: ChatResponse = await api.chat({
        question: trimmed,
        conversation_id: conversationId,
        workspace_id: activeWorkspaceId,
      })
      if (data.conversation_id) setConversationId(data.conversation_id)

      const assistantMessage: ChatMessage = {
        id: makeId(),
        role: 'assistant',
        content: data.answer,
        citations: data.citations ?? [],
        evidenceKinds: data.evidence_kinds ?? [],
      }
      setMessages((prev) => [...prev, assistantMessage])
      loadUsage()
    } catch (error) {
      if (error instanceof ApiError && error.isQuotaExceeded) {
        setQuotaError(error.message)
      }
      const message =
        error instanceof ApiError
          ? error.message
          : error instanceof TypeError
            ? "No s'ha pogut connectar amb l'API. Comprova que el servidor estigui en marxa al port 8000."
            : "S'ha produït un error inesperat."
      setMessages((prev) => [
        ...prev,
        { id: makeId(), role: 'assistant', content: message, error: true },
      ])
    } finally {
      setSending(false)
    }
  }

  function startNewConversation() {
    setMessages([])
    setConversationId(null)
    setInput('')
    setQuotaError(null)
  }

  if (authLoading) {
    return (
      <main className="app">
        <div className="empty" role="status" aria-live="polite">
          Carregant la sessió...
        </div>
      </main>
    )
  }

  if (authError && !user) {
    return (
      <main className="app auth-app">
        <section className="auth-card">
          <p className="form-error" role="alert">
            {authError}
          </p>
          <div className="auth-actions">
            <button type="button" className="primary" onClick={retrySession}>
              Torna-ho a provar
            </button>
            <button type="button" className="secondary" onClick={resetSession}>
              Tanca la sessió
            </button>
          </div>
        </section>
      </main>
    )
  }

  if (!user) {
    return (
      <AuthScreen
        initialMode={authMode}
        onAuthenticated={handleAuthenticated}
        onGuest={handleGuest}
        onSwitchToOptimal={onSwitchToOptimal}
      />
    )
  }

  const isGuest = Boolean(user.is_guest)
  const activeWorkspace = workspaces.find((w) => w.id === activeWorkspaceId) ?? null
  const quotaExhausted = usage ? usage.remaining <= 0 : false

  return (
    <main className="app">
      <header className="header">
        <div>
          <p className="eyebrow">Research-grounded nutrition</p>
          <h1>Nutrition Research Assistant</h1>
          <p className="subtitle">
            Respostes basades en el marc nutricional del propietari i recerca externa citada.
          </p>
        </div>
        <div className="header-controls">
          {activeWorkspace && (
            <div className="workspace-bar">
              {workspaces.length > 1 && (
                <label className="workspace-switcher">
                  <span>Espai de treball</span>
                  <select
                    className="input select"
                    value={activeWorkspace.id}
                    onChange={(e) => handleWorkspaceChange(e.target.value)}
                  >
                    {workspaces.map((w) => (
                      <option key={w.id} value={w.id}>
                        {w.name} ({w.plan})
                      </option>
                    ))}
                  </select>
                </label>
              )}
              {usage ? (
                <p
                  className={`usage ${quotaExhausted ? 'usage-exhausted' : ''}`}
                  aria-live="polite"
                >
                  {usage.query_count} / {usage.monthly_query_limit} preguntes aquest mes
                  {quotaExhausted && ' · límit assolit'}
                </p>
              ) : usageError ? (
                <p className="usage usage-error" role="status">
                  {usageError}
                </p>
              ) : (
                <p className="usage" role="status">
                  Carregant l&apos;ús...
                </p>
              )}
              {isGuest && (
                <p className="guest-note" role="status">
                  Límit compartit entre tots els convidats. Crea un compte per tenir 50 preguntes
                  al mes i historial privat.
                </p>
              )}
            </div>
          )}
          <div className="header-actions">
            <span className="user-name">{isGuest ? 'Convidat' : user.display_name}</span>
            <button className="secondary" type="button" onClick={startNewConversation}>
              Nova conversa
            </button>
            {isGuest ? (
              <button className="primary" type="button" onClick={handleUpgradeToAccount}>
                Crea un compte
              </button>
            ) : (
              <button className="secondary" type="button" onClick={() => void handleLogout()}>
                Tanca la sessió
              </button>
            )}
          </div>
        </div>
      </header>

      <OptimalToggle onSwitch={onSwitchToOptimal} />

      {quotaError && (
        <p className="form-error" role="alert">
          {quotaError}
        </p>
      )}

      <section className="suggestions" aria-label="Preguntes suggerides">
        <p className="section-label">Preguntes suggerides</p>
        <div className="chips">
          {PREDEFINED_QUESTIONS.map((q) => (
            <button
              key={q}
              type="button"
              className="chip"
              onClick={() => void sendQuestion(q)}
              disabled={sending || quotaExhausted}
            >
              {q}
            </button>
          ))}
        </div>
      </section>

      <section className="chat" aria-label="Conversa">
        {messages.length === 0 ? (
          <div className="empty">
            <p>Fes una pregunta sobre nutrició. Les respostes inclouran cites quan hi hagi evidència.</p>
          </div>
        ) : (
          <div className="messages">
            {messages.map((msg) => (
              <article key={msg.id} className={`message ${msg.role} ${msg.error ? 'error-msg' : ''}`}>
                <div className="message-role">{msg.role === 'user' ? 'Tu' : 'Assistent'}</div>
                <p className="message-content">{msg.content}</p>

                {msg.evidenceKinds && msg.evidenceKinds.length > 0 && (
                  <div className="badges" aria-label="Tipus d'evidència">
                    {msg.evidenceKinds.map((kind) => (
                      <span key={kind} className={`badge badge-${kind}`}>
                        {evidenceLabel(kind)}
                      </span>
                    ))}
                  </div>
                )}

                {msg.citations && msg.citations.length > 0 && (
                  <div className="citations">
                    <p className="citations-title">Cites</p>
                    <ul>
                      {msg.citations.map((c, i) => (
                        <li key={`${msg.id}-c-${i}`} className="citation">
                          <span className={`badge badge-${c.kind}`}>{evidenceLabel(c.kind)}</span>
                          <span className="citation-main">
                            {safeCitationUrl(c.url) ? (
                              <a href={safeCitationUrl(c.url) ?? undefined} target="_blank" rel="noreferrer">
                                {c.title}
                              </a>
                            ) : (
                              <span>{c.title}</span>
                            )}
                            {c.reference && <span className="citation-ref"> {c.reference}</span>}
                            {c.note && <span className="citation-note"> — {c.note}</span>}
                          </span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </article>
            ))}
            {sending && (
              <div className="message assistant pending" role="status" aria-live="polite">
                <div className="message-role">Assistent</div>
                <p className="message-content">Buscant evidència...</p>
              </div>
            )}
          </div>
        )}
      </section>

      <form
        className="composer"
        onSubmit={(e) => {
          e.preventDefault()
          void sendQuestion(input)
        }}
      >
        <label className="sr-only" htmlFor="question">
          La teva pregunta
        </label>
        <textarea
          id="question"
          className="input"
          rows={3}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Escriu una pregunta nutricional..."
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
              e.preventDefault()
              void sendQuestion(input)
            }
          }}
        />
        <div className="composer-actions">
          <p className="disclaimer">{DISCLAIMER}</p>
          <button
            type="submit"
            className="primary"
            disabled={sending || input.trim().length === 0 || quotaExhausted}
          >
            {sending ? 'Enviant...' : 'Enviar'}
          </button>
        </div>
      </form>
    </main>
  )
}

export default App
