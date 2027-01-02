import { act, cleanup, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ChatWidget } from './ChatWidget'
import uiToggleCode from '../public/optimal-nutrition/ui-toggle.js?raw'

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

type StaticHarness = {
  win: Window & typeof globalThis
  doc: Document
  frame: HTMLIFrameElement
  chatWindow: HTMLElement
  launcher: HTMLElement
  posted: Array<{ data: Record<string, unknown>; targetOrigin: string }>
  cleanup: () => void
}

function setupStaticPage(lang: string, mainHtml: string): StaticHarness {
  const host = document.createElement('iframe')
  host.src = `${window.location.origin}/__ui_toggle_test__`
  document.body.appendChild(host)
  const win = host.contentWindow as Window & typeof globalThis
  const doc = win.document
  doc.open()
  doc.write('<!doctype html><html><head></head><body></body></html>')
  doc.close()
  doc.documentElement.lang = lang
  doc.body.innerHTML = `
    <main>
      <details class="sec" id="sec-2">
        <summary data-h="1"><span class="ttl">2. Avoid or reduce macronutrients in artificially high and harmful proportions</span></summary>
        <div class="sec-body">
          <h2>Fat (oils) Omega-6</h2>
          <p>→ Main cause of overweight and health problems.</p>
          ${mainHtml}
        </div>
      </details>
    </main>
    <div class="ai-chat-window" id="aiChatWindow" hidden>
      <iframe id="aiChatFrame" title="Nutritional AI Assistant" src="/?widget=1&amp;lang=${lang}"></iframe>
    </div>
    <button class="ai-launcher" id="aiLauncher" type="button" aria-expanded="false"></button>
  `
  const frame = doc.getElementById('aiChatFrame') as HTMLIFrameElement
  const chatWindow = doc.getElementById('aiChatWindow') as HTMLElement
  const launcher = doc.getElementById('aiLauncher') as HTMLElement
  const posted: Array<{ data: Record<string, unknown>; targetOrigin: string }> = []
  Object.defineProperty(frame.contentWindow, 'postMessage', {
    configurable: true,
    value: (data: Record<string, unknown>, targetOrigin: string) => {
      posted.push({ data, targetOrigin })
    },
  })

  const run = new Function('window', 'document', 'MutationObserver', uiToggleCode) as (
    w: Window & typeof globalThis,
    d: Document,
    mo: typeof MutationObserver,
  ) => void
  run(win, doc, win.MutationObserver)

  return {
    win,
    doc,
    frame,
    chatWindow,
    launcher,
    posted,
    cleanup: () => host.remove(),
  }
}

function notifyWidgetReady(h: StaticHarness) {
  h.win.dispatchEvent(
    new h.win.MessageEvent('message', {
      data: { type: 'nutrition-widget-ready' },
      origin: h.win.location.origin,
      source: h.frame.contentWindow,
    }),
  )
}

function askMessages(h: StaticHarness) {
  return h.posted.filter((m) => m.data.type === 'nutrition-ask')
}

describe('Summary Why links -> AI assistant bridge (ui-toggle.js)', () => {
  const harnesses: StaticHarness[] = []
  function make(lang: string, html: string) {
    const h = setupStaticPage(lang, html)
    harnesses.push(h)
    return h
  }

  afterEach(() => {
    while (harnesses.length) harnesses.pop()!.cleanup()
  })

  it('opens the AI window and asks in Catalan with section context once ready', () => {
    const h = make(
      'ca',
      '<p>Evitar oli d’oliva que no sigui “verge extra”, té menys omega-6 però està molt oxidat. <strong><button type="button" class="why-btn">→ Perquè?</button></strong></p>',
    )
    const btn = h.doc.querySelector<HTMLButtonElement>('.why-btn')!

    btn.click()
    expect(h.chatWindow.hidden).toBe(false)
    expect(h.launcher.getAttribute('aria-expanded')).toBe('true')
    expect(askMessages(h)).toHaveLength(0)

    notifyWidgetReady(h)
    const asks = askMessages(h)
    expect(asks).toHaveLength(1)
    expect(asks[0].targetOrigin).toBe(h.win.location.origin)
    expect(asks[0].data).toEqual({
      type: 'nutrition-ask',
      lang: 'ca',
      question:
        'Avoid or reduce macronutrients in artificially high and harmful proportions\nFat (oils) Omega-6\n→ Main cause of overweight and health problems.\nEvitar oli d’oliva que no sigui “verge extra”, té menys omega-6 però està molt oxidat. → Perquè?',
    })
  })

  it('builds Spanish and English questions with section context and handles bold-span suffixes', () => {
    const es = make(
      'es',
      '<p>Evitar el aceite de oliva que no sea “virgen extra”, tiene menos omega-6 pero está muy oxidado. <strong><button type="button" class="why-btn">→ ¿Por qué?</button></strong></p>',
    )
    es.doc.querySelector<HTMLButtonElement>('.why-btn')!.click()
    notifyWidgetReady(es)
    expect(askMessages(es)[0].data).toEqual({
      type: 'nutrition-ask',
      lang: 'es',
      question:
        'Avoid or reduce macronutrients in artificially high and harmful proportions\nFat (oils) Omega-6\n→ Main cause of overweight and health problems.\nEvitar el aceite de oliva que no sea “virgen extra”, tiene menos omega-6 pero está muy oxidado. → ¿Por qué?',
    })

    const en = make(
      'en',
      '<p><strong>Completely avoid artificial additives (preservatives, sweeteners, flavorings, etc) in foods. <button type="button" class="why-btn">→ Why?</button></strong></p>',
    )
    en.doc.querySelector<HTMLButtonElement>('.why-btn')!.click()
    notifyWidgetReady(en)
    expect(askMessages(en)[0].data).toEqual({
      type: 'nutrition-ask',
      lang: 'en',
      question:
        'Avoid or reduce macronutrients in artificially high and harmful proportions\nFat (oils) Omega-6\n→ Main cause of overweight and health problems.\nCompletely avoid artificial additives (preservatives, sweeteners, flavorings, etc) in foods. → Why?',
    })
  })

  it('does nothing for non-Why arrows, ignores untrusted ready events, and supports repeat clicks', () => {
    const h = make(
      'en',
      '<p>→ To maximize health</p><p>First statement. <button type="button" class="why-btn">→ Why?</button></p>',
    )
    h.doc.querySelector<HTMLElement>('main p')!.click()
    expect(h.chatWindow.hidden).toBe(true)
    expect(askMessages(h)).toHaveLength(0)

    const btn = h.doc.querySelector<HTMLButtonElement>('.why-btn')!
    btn.click()
    expect(h.chatWindow.hidden).toBe(false)
    expect(askMessages(h)).toHaveLength(0)
    // Untrusted origin or wrong source window must not unlock the queue.
    h.win.dispatchEvent(
      new h.win.MessageEvent('message', {
        data: { type: 'nutrition-widget-ready' },
        origin: 'https://evil.example.com',
        source: h.frame.contentWindow,
      }),
    )
    h.win.dispatchEvent(
      new h.win.MessageEvent('message', {
        data: { type: 'nutrition-widget-ready' },
        origin: h.win.location.origin,
        source: h.win,
      }),
    )
    expect(askMessages(h)).toHaveLength(0)

    notifyWidgetReady(h)
    expect(askMessages(h)).toHaveLength(1)
    expect(askMessages(h)[0].data.question).toBe(
      'Avoid or reduce macronutrients in artificially high and harmful proportions\nFat (oils) Omega-6\n→ Main cause of overweight and health problems.\nFirst statement. → Why?'
    )
    // Ready sent again (e.g. StrictMode remount) must not re-send already delivered questions.
    notifyWidgetReady(h)
    expect(askMessages(h)).toHaveLength(1)

    // Outside click closes the chat; clicking another Why link reopens it and asks right away.
    h.doc.body.click()
    expect(h.chatWindow.hidden).toBe(true)
    btn.click()
    expect(h.chatWindow.hidden).toBe(false)
    expect(askMessages(h)).toHaveLength(2)
  })
})

describe('ChatWidget external ask bridge (nutrition-ask)', () => {
  beforeEach(() => {
    localStorage.clear()
  })

  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
  })

  function dispatchAsk(question: string, lang: 'ca' | 'es' | 'en', origin = window.location.origin) {
    act(() => {
      window.dispatchEvent(
        new MessageEvent('message', {
          data: { type: 'nutrition-ask', question, lang },
          origin,
        }),
      )
    })
  }

  it('shows the question as a new user message, asks /api/public/chat automatically, and renders the answer', async () => {
    const answer = 'Respuesta basada en el marco nutricional.'
    const fetchMock = vi.fn<typeof fetch>(() =>
      Promise.resolve(jsonResponse({ answer, conversation_id: 'why-conv-1' })),
    )
    vi.stubGlobal('fetch', fetchMock)

    const { container } = render(<ChatWidget initialLang="en" />)
    const question = 'Why is it true that "Avoid olive oil that is not extra virgin"?'
    dispatchAsk(question, 'es')

    const userBubble = container.querySelector('.chat-widget-message.user')
    expect(userBubble).toHaveTextContent(question)
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Asistente de IA nutricional')
    expect(screen.getByRole('status')).toHaveTextContent('Pensando…')
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('/api/public/chat')
    expect(init?.method).toBe('POST')
    expect(JSON.parse(String(init?.body))).toEqual({
      question,
      conversation_id: null,
      language: 'es',
    })

    expect(await screen.findByText(answer)).toBeInTheDocument()
    const bubbles = container.querySelectorAll('.chat-widget-message')
    expect(bubbles).toHaveLength(2)
    expect(bubbles[0].className).toContain('user')
    expect(bubbles[1].className).toContain('assistant')
    expect(bubbles[1].textContent).toBe(answer)
    expect(screen.queryByRole('status')).not.toBeInTheDocument()
  })

  it('ignores nutrition-ask messages from foreign origins', () => {
    const fetchMock = vi.fn<typeof fetch>(() => Promise.resolve(jsonResponse({ answer: 'x' })))
    vi.stubGlobal('fetch', fetchMock)

    const { container } = render(<ChatWidget initialLang="en" />)
    dispatchAsk('Injected question?', 'en', 'https://evil.example.com')

    expect(fetchMock).not.toHaveBeenCalled()
    expect(container.querySelectorAll('.chat-widget-message')).toHaveLength(0)
  })

  it('does not drop rapid consecutive Why questions while an earlier one is still in flight', async () => {
    const resolvers: Array<(r: Response) => void> = []
    const fetchMock = vi.fn<typeof fetch>(
      () => new Promise<Response>((resolve) => resolvers.push(resolve)),
    )
    vi.stubGlobal('fetch', fetchMock)

    const { container } = render(<ChatWidget initialLang="en" />)
    dispatchAsk('First why question?', 'en')
    dispatchAsk('Second why question?', 'en')

    expect(fetchMock).toHaveBeenCalledTimes(2)
    expect(container.querySelectorAll('.chat-widget-message.user')).toHaveLength(2)
    expect(screen.getByRole('status')).toBeInTheDocument()

    await act(async () => {
      resolvers[0](jsonResponse({ answer: 'First answer', conversation_id: 'c' }))
    })
    expect(await screen.findByText('First answer')).toBeInTheDocument()
    expect(screen.getByRole('status')).toBeInTheDocument()

    await act(async () => {
      resolvers[1](jsonResponse({ answer: 'Second answer', conversation_id: 'c' }))
    })
    await waitFor(() => expect(screen.queryByRole('status')).not.toBeInTheDocument())
    expect(screen.getByText('Second answer')).toBeInTheDocument()
  })

  it('announces nutrition-widget-ready to the parent window when embedded in an iframe', () => {
    const parentPost = vi.fn()
    const originalParent = Object.getOwnPropertyDescriptor(window, 'parent')
    Object.defineProperty(window, 'parent', {
      configurable: true,
      value: { postMessage: parentPost },
    })
    try {
      render(<ChatWidget initialLang="ca" />)
      expect(parentPost).toHaveBeenCalledWith(
        { type: 'nutrition-widget-ready' },
        window.location.origin,
      )
    } finally {
      if (originalParent) Object.defineProperty(window, 'parent', originalParent)
      else delete (window as { parent?: Window }).parent
    }
  })

  it('shows a localized error bubble instead of failing silently when a Why ask fails', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>(() => Promise.reject(new TypeError('network down'))),
    )
    const { container } = render(<ChatWidget initialLang="ca" />)
    dispatchAsk('Statement X. → Perquè?', 'ca')

    expect(await screen.findByText("No s'ha pogut obtenir la resposta. Torna-ho a provar.")).toBeInTheDocument()
    expect(container.querySelector('.chat-widget-message.user')).toHaveTextContent(
      'Statement X. → Perquè?',
    )
  })
})
