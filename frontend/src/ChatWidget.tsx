import { useCallback, useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { api } from './api'
import { PREDEFINED_QUESTIONS } from './predefinedQuestions'
import './ChatWidget.css'

export type WidgetLang = 'ca' | 'es' | 'en'

const TITLES: Record<WidgetLang, string> = {
  ca: "Assistent d'IA nutricional",
  es: 'Asistente de IA nutricional',
  en: 'Nutritional AI Assistant',
}

const THINKING: Record<WidgetLang, string> = {
  ca: 'Pensant…',
  es: 'Pensando…',
  en: 'Thinking…',
}

const LANG_MESSAGE_TYPE = 'nutrition-lang'
const ASK_MESSAGE_TYPE = 'nutrition-ask'
const READY_MESSAGE_TYPE = 'nutrition-widget-ready'

const ERROR_TEXT: Record<WidgetLang, string> = {
  ca: "No s'ha pogut obtenir la resposta. Torna-ho a provar.",
  es: 'No se ha podido obtener la respuesta. Inténtalo de nuevo.',
  en: 'Could not get an answer. Please try again.',
}

type WidgetMessage = {
  id: string
  role: 'user' | 'assistant'
  content: string
}

function isWidgetLang(value: unknown): value is WidgetLang {
  return value === 'ca' || value === 'es' || value === 'en'
}

function makeId(): string {
  return `${Date.now()}-${Math.random().toString(16).slice(2)}`
}

type Props = {
  initialLang?: WidgetLang
}

export function ChatWidget({ initialLang = 'ca' }: Props) {
  const [lang, setLang] = useState<WidgetLang>(initialLang)
  const [questionIndex, setQuestionIndex] = useState(0)
  const [messages, setMessages] = useState<WidgetMessage[]>([])
  const [input, setInput] = useState('')
  const [sending, setSending] = useState(false)
  const conversationIdRef = useRef<string | null>(null)
  const langRef = useRef<WidgetLang>(initialLang)
  const inFlightRef = useRef(0)
  const messagesRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    langRef.current = lang
  }, [lang])

  const sendQuestion = useCallback(async (question: string, languageOverride?: WidgetLang) => {
    const trimmed = question.trim()
    if (!trimmed) return
    const targetLang = languageOverride ?? langRef.current

    setMessages((prev) => [...prev, { id: makeId(), role: 'user', content: trimmed }])
    setInput('')
    inFlightRef.current += 1
    setSending(true)

    try {
      const data = await api.publicChat({
        question: trimmed,
        conversation_id: conversationIdRef.current,
        language: targetLang,
      })
      if (data.conversation_id) conversationIdRef.current = data.conversation_id
      setMessages((prev) => [
        ...prev,
        { id: makeId(), role: 'assistant', content: data.answer },
      ])
    } catch {
      setMessages((prev) => [
        ...prev,
        { id: makeId(), role: 'assistant', content: ERROR_TEXT[targetLang] },
      ])
    } finally {
      inFlightRef.current -= 1
      if (inFlightRef.current === 0) setSending(false)
    }
  }, [])

  useEffect(() => {
    function handleMessage(event: MessageEvent) {
      if (event.origin !== window.location.origin) return
      if (event.data?.type === LANG_MESSAGE_TYPE) {
        if (isWidgetLang(event.data.lang)) setLang(event.data.lang)
        return
      }
      if (event.data?.type === ASK_MESSAGE_TYPE) {
        const msgLang = isWidgetLang(event.data.lang) ? event.data.lang : undefined
        if (msgLang) setLang(msgLang)
        if (typeof event.data.question === 'string') {
          void sendQuestion(event.data.question, msgLang)
        }
      }
    }
    window.addEventListener('message', handleMessage)
    if (window.parent && window.parent !== window) {
      window.parent.postMessage({ type: READY_MESSAGE_TYPE }, window.location.origin)
    }
    return () => window.removeEventListener('message', handleMessage)
  }, [sendQuestion])

  useEffect(() => {
    const el = messagesRef.current
    if (el) el.scrollTop = el.scrollHeight
  }, [messages, sending])

  function handleSubmit(event: FormEvent) {
    event.preventDefault()
    if (!sending) void sendQuestion(input)
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault()
      if (!sending) void sendQuestion(input)
    }
  }

  const currentQuestion = PREDEFINED_QUESTIONS[questionIndex][lang]

  return (
    <div className="chat-widget">
      <header className="chat-widget-header">
        <h1 className="chat-widget-title">{TITLES[lang]}</h1>
      </header>

      <div className="chat-widget-messages" role="log" aria-live="polite" ref={messagesRef}>
        {messages.map((message) => (
          <div key={message.id} className={`chat-widget-message ${message.role}`}>
            {message.content}
          </div>
        ))}
        {sending && (
          <div className="chat-widget-thinking" role="status">
            <span className="chat-widget-thinking-dots" aria-hidden="true">
              <i />
              <i />
              <i />
            </span>
            {THINKING[lang]}
          </div>
        )}
      </div>

      <div className="chat-widget-question-bar">
        <button
          type="button"
          className="chat-widget-prev-question"
          aria-label="Previous question"
          onClick={() =>
            setQuestionIndex((index) => (index - 1 + PREDEFINED_QUESTIONS.length) % PREDEFINED_QUESTIONS.length)
          }
        >
          <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" focusable="false">
            <path
              d="M15 18l-6-6 6-6"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>
        </button>
        <button
          type="button"
          className="chat-widget-question-text"
          onClick={() => void sendQuestion(currentQuestion)}
        >
          {currentQuestion}
        </button>
        <button
          type="button"
          className="chat-widget-next-question"
          aria-label="Next question"
          onClick={() =>
            setQuestionIndex((index) => (index + 1) % PREDEFINED_QUESTIONS.length)
          }
        >
          <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" focusable="false">
            <path
              d="M15 18l-6-6 6-6"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>
        </button>
      </div>

      <form className="chat-widget-composer" onSubmit={handleSubmit}>
        <textarea
          className="chat-widget-input"
          aria-label="Question"
          rows={1}
          value={input}
          onChange={(event) => setInput(event.target.value)}
          onKeyDown={handleKeyDown}
        />
        <button
          type="submit"
          className="chat-widget-send"
          aria-label="Send"
          disabled={sending || input.trim().length === 0}
        >
          <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" focusable="false">
            <path
              d="M4 12h15m-6-6 6 6-6 6"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>
        </button>
      </form>
    </div>
  )
}
