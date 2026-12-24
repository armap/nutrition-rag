import { act, cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ChatWidget, type WidgetLang } from './ChatWidget'
import { TOKEN_STORAGE_KEY } from './api'

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function mockApi(handler: (url: string, init?: RequestInit) => Response | Promise<Response>) {
  const fetchMock = vi.fn<typeof fetch>((input, init) =>
    Promise.resolve(handler(String(input), init)),
  )
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

beforeEach(() => {
  localStorage.clear()
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('ChatWidget', () => {
  it.each<[WidgetLang, string]>([
    ['ca', "Assistent d'IA nutricional"],
    ['es', 'Asistente de IA nutricional'],
    ['en', 'Nutritional AI Assistant'],
  ])('renders the %s title and no other static text', (lang, title) => {
    const { container } = render(<ChatWidget initialLang={lang} />)

    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent(title)
    expect(container.textContent).toBe(title)
    expect(screen.getByRole('textbox')).toHaveValue('')
    expect(screen.getByRole('button', { name: 'Send' })).toBeDisabled()
  })

  it('switches the title on same-origin nutrition-lang messages and ignores other origins', () => {
    render(<ChatWidget initialLang="ca" />)
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent(
      "Assistent d'IA nutricional",
    )

    act(() => {
      window.dispatchEvent(
        new MessageEvent('message', {
          data: { type: 'nutrition-lang', lang: 'en' },
          origin: 'https://evil.example.com',
        }),
      )
    })
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent(
      "Assistent d'IA nutricional",
    )

    act(() => {
      window.dispatchEvent(
        new MessageEvent('message', {
          data: { type: 'nutrition-lang', lang: 'es' },
          origin: window.location.origin,
        }),
      )
    })
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent(
      'Asistente de IA nutricional',
    )

    act(() => {
      window.dispatchEvent(
        new MessageEvent('message', {
          data: { type: 'nutrition-lang', lang: 'en' },
          origin: window.location.origin,
        }),
      )
    })
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent(
      'Nutritional AI Assistant',
    )
  })

  it('contains no login, quota, research-grounded, disclaimer or citation UI', () => {
    const { container } = render(<ChatWidget initialLang="ca" />)
    const text = (container.textContent ?? '').toLowerCase()

    for (const forbidden of [
      'login',
      'sign in',
      'signin',
      'register',
      'convidat',
      'guest',
      '10 preguntes',
      'quota',
      'límit',
      'research-grounded',
      'respostes basades',
      'consell mèdic',
      'disclaimer',
      'cites',
      'preguntes suggerides',
    ]) {
      expect(text).not.toContain(forbidden)
    }
    expect(container.querySelectorAll('a')).toHaveLength(0)
    expect(screen.queryByRole('tab')).not.toBeInTheDocument()
  })

  it('posts to /api/public/chat without auth and renders only the plain answer', async () => {
    localStorage.setItem(TOKEN_STORAGE_KEY, 'should-not-be-sent')
    const user = userEvent.setup()
    const answer = 'La proteïna depèn del pes corporal.'
    const fetchMock = mockApi((url) => {
      if (url === '/api/public/chat') {
        return jsonResponse({
          answer,
          citations: [
            {
              kind: 'pubmed',
              title: 'Estudi sobre proteïna',
              source: 'PubMed',
              url: 'https://pubmed.ncbi.nlm.nih.gov/12345/',
              reference: 'PMID: 12345',
            },
          ],
          evidence_kinds: ['pubmed'],
          disclaimer: 'Això no és consell mèdic.',
          conversation_id: 'pub-conv-1',
        })
      }
      throw new Error(`Unexpected request: ${url}`)
    })

    const { container } = render(<ChatWidget initialLang="en" />)
    await user.type(screen.getByRole('textbox'), 'Quina proteïna?')
    await user.click(screen.getByRole('button', { name: 'Send' }))

    expect(await screen.findByText(answer)).toBeInTheDocument()
    expect(screen.getByText('Quina proteïna?')).toBeInTheDocument()

    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('/api/public/chat')
    expect(init?.method).toBe('POST')
    expect(init?.headers).toEqual({ 'Content-Type': 'application/json' })
    expect(JSON.parse(String(init?.body))).toEqual({
      question: 'Quina proteïna?',
      conversation_id: null,
    })

    const assistant = document.querySelector('.chat-widget-message.assistant')
    expect(assistant).toHaveTextContent(answer)
    expect(assistant?.textContent).toBe(answer)
    expect(container.textContent).not.toContain('Això no és consell mèdic.')
    expect(container.textContent).not.toContain('Estudi sobre proteïna')
    expect(container.textContent).not.toContain('PMID: 12345')
    expect(container.querySelectorAll('a')).toHaveLength(0)
  })

  it('keeps conversation_id for follow-up questions and allows unlimited messages', async () => {
    const user = userEvent.setup()
    const fetchMock = mockApi((url) => {
      if (url === '/api/public/chat') {
        return jsonResponse({ answer: 'Resposta', conversation_id: 'pub-conv-7' })
      }
      throw new Error(`Unexpected request: ${url}`)
    })

    render(<ChatWidget initialLang="en" />)
    const input = screen.getByRole('textbox')
    await user.type(input, 'Primera pregunta{Enter}')
    expect(await screen.findByText('Resposta')).toBeInTheDocument()

    await user.type(input, 'Segona pregunta{Enter}')
    await waitFor(() => {
      const calls = fetchMock.mock.calls.filter(([url]) => url === '/api/public/chat')
      expect(calls).toHaveLength(2)
      expect(JSON.parse(String(calls[1][1]?.body))).toEqual({
        question: 'Segona pregunta',
        conversation_id: 'pub-conv-7',
      })
    })
    expect(screen.getAllByText('Resposta')).toHaveLength(2)
  })

  it('shows a localized thinking message while waiting and hides it once the answer arrives', async () => {
    const user = userEvent.setup()
    let resolveResponse: (response: Response) => void = () => {}
    mockApi(
      () =>
        new Promise<Response>((resolve) => {
          resolveResponse = resolve
        }),
    )

    render(<ChatWidget initialLang="ca" />)
    expect(screen.queryByRole('status')).not.toBeInTheDocument()

    await user.type(screen.getByRole('textbox'), 'Quina proteïna?{Enter}')
    expect(await screen.findByRole('status')).toHaveTextContent('Pensant…')

    act(() => {
      window.dispatchEvent(
        new MessageEvent('message', {
          data: { type: 'nutrition-lang', lang: 'es' },
          origin: window.location.origin,
        }),
      )
    })
    expect(screen.getByRole('status')).toHaveTextContent('Pensando…')

    await act(async () => {
      resolveResponse(jsonResponse({ answer: 'Resposta final', conversation_id: 'c1' }))
    })
    expect(await screen.findByText('Resposta final')).toBeInTheDocument()
    expect(screen.queryByRole('status')).not.toBeInTheDocument()
  })
})
