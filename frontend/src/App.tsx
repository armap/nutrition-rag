import { useState } from 'react'
import './App.css'

type EvidenceKind = 'framework' | 'pubmed' | 'expert_opinion' | 'social_media'

type Citation = {
  kind: EvidenceKind
  title: string
  source: string
  url?: string | null
  reference?: string | null
  note?: string | null
}

type ChatResponse = {
  answer: string
  citations: Citation[]
  evidence_kinds: EvidenceKind[]
  disclaimer: string
  conversation_id?: string | null
}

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
  'Això no és consell mèdic. La recerca en nutrició pot ser incerta o contradictòria; consulta un professional de salut qualificat per a orientació personal.'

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

function makeId(): string {
  return `${Date.now()}-${Math.random().toString(16).slice(2)}`
}

function App() {
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [input, setInput] = useState('')
  const [conversationId, setConversationId] = useState<string | null>(null)
  const [sending, setSending] = useState(false)

  async function sendQuestion(question: string) {
    const trimmed = question.trim()
    if (!trimmed || sending) return

    const userMessage: ChatMessage = { id: makeId(), role: 'user', content: trimmed }
    setMessages((prev) => [...prev, userMessage])
    setInput('')
    setSending(true)

    try {
      const apiBase = import.meta.env.VITE_API_BASE_URL ?? ''
      const response = await fetch(`${apiBase}/api/chat`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          question: trimmed,
          conversation_id: conversationId,
        }),
      })

      if (!response.ok) {
        throw new Error(`L'API ha retornat l'estat ${response.status}.`)
      }

      const data = (await response.json()) as ChatResponse
      if (data.conversation_id) setConversationId(data.conversation_id)

      const assistantMessage: ChatMessage = {
        id: makeId(),
        role: 'assistant',
        content: data.answer,
        citations: data.citations ?? [],
        evidenceKinds: data.evidence_kinds ?? [],
      }
      setMessages((prev) => [...prev, assistantMessage])
    } catch (error) {
      const message =
        error instanceof TypeError
          ? "No s'ha pogut connectar amb l'API. Comprova que el servidor estigui en marxa al port 8000."
          : error instanceof Error
            ? error.message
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
  }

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
        <button className="secondary" type="button" onClick={startNewConversation}>
          Nova conversa
        </button>
      </header>

      <section className="suggestions" aria-label="Preguntes suggerides">
        <p className="section-label">Preguntes suggerides</p>
        <div className="chips">
          {PREDEFINED_QUESTIONS.map((q) => (
            <button
              key={q}
              type="button"
              className="chip"
              onClick={() => void sendQuestion(q)}
              disabled={sending}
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
                            {c.url ? (
                              <a href={c.url} target="_blank" rel="noreferrer">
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
          <button type="submit" className="primary" disabled={sending || input.trim().length === 0}>
            {sending ? 'Enviant...' : 'Enviar'}
          </button>
        </div>
      </form>
    </main>
  )
}

export default App
