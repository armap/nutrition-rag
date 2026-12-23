import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App, { WORKSPACE_STORAGE_KEY } from './App'
import { TOKEN_STORAGE_KEY } from './api'

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

const USER = { id: 'u1', email: 'aina@example.cat', display_name: 'Aina' }
const WORKSPACE_1 = {
  id: 'w1',
  name: 'Espai Principal',
  slug: 'espai-principal',
  plan: 'free',
  monthly_query_limit: 50,
  role: 'owner',
}
const WORKSPACE_2 = {
  id: 'w2',
  name: 'Laboratori',
  slug: 'laboratori',
  plan: 'pro',
  monthly_query_limit: 1000,
  role: 'member',
}
const USAGE_1 = {
  workspace_id: 'w1',
  plan: 'free',
  period: '2026-12',
  query_count: 12,
  monthly_query_limit: 50,
  remaining: 38,
}
const USAGE_2 = {
  workspace_id: 'w2',
  plan: 'pro',
  period: '2026-12',
  query_count: 3,
  monthly_query_limit: 1000,
  remaining: 997,
}

type RouteHandler = (url: string, init?: RequestInit) => Response | Promise<Response>

function mockApi(handler: RouteHandler) {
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

describe('auth flow', () => {
  it('hydrates the session on load using GET /api/auth/me and shows usage', async () => {
    localStorage.setItem(TOKEN_STORAGE_KEY, 'saved-token')
    const fetchMock = mockApi((url, init) => {
      if (url === '/api/auth/me') {
        expect(init?.headers).toEqual({ Authorization: 'Bearer saved-token' })
        return jsonResponse({ user: USER, workspaces: [WORKSPACE_1] })
      }
      if (url === '/api/workspaces/w1/usage') return jsonResponse(USAGE_1)
      throw new Error(`Unexpected request: ${url}`)
    })

    render(<App />)
    expect(await screen.findByText('12 / 50 preguntes aquest mes')).toBeInTheDocument()
    expect(screen.getByText('Aina')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Tanca la sessió' })).toBeInTheDocument()
    expect(screen.queryByRole('tab', { name: 'Inicia la sessió' })).not.toBeInTheDocument()
    expect(fetchMock).toHaveBeenCalledTimes(2)
  })

  it('shows a retry state when /api/auth/me fails with a server error', async () => {
    localStorage.setItem(TOKEN_STORAGE_KEY, 'saved-token')
    mockApi(() => jsonResponse({ detail: 'Servei no disponible' }, 500))

    render(<App />)
    expect(await screen.findByRole('alert')).toHaveTextContent("No s'ha pogut carregar la sessió")
    await userEvent.click(screen.getByRole('button', { name: 'Tanca la sessió' }))
    expect(screen.getByRole('tab', { name: 'Inicia la sessió' })).toBeInTheDocument()
    expect(localStorage.getItem(TOKEN_STORAGE_KEY)).toBeNull()
  })

  it('validates minimum password length and registers a new account + workspace', async () => {
    const user = userEvent.setup()
    const fetchMock = mockApi((url) => {
      if (url === '/api/auth/register') {
        return jsonResponse(
          {
            token: 'new-token',
            user: USER,
            workspace: { ...WORKSPACE_1, role: undefined },
          },
          201,
        )
      }
      if (url === '/api/workspaces/w1/usage') return jsonResponse(USAGE_1)
      throw new Error(`Unexpected request: ${url}`)
    })

    render(<App />)
    await user.click(screen.getByRole('tab', { name: 'Crea un compte' }))
    await user.type(screen.getByLabelText('Correu electrònic'), 'aina@example.cat')
    await user.type(screen.getByLabelText(/Contrasenya/), 'curt')
    await user.type(screen.getByLabelText('Nom visible'), 'Aina')
    await user.type(screen.getByLabelText("Nom de l'espai de treball"), 'Espai Principal')
    await user.click(screen.getByRole('button', { name: 'Crea el compte i l’espai' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('almenys 8 caràcters')
    expect(fetchMock).not.toHaveBeenCalled()

    await user.type(screen.getByLabelText(/Contrasenya/), 'prova12345')
    await user.click(screen.getByRole('button', { name: 'Crea el compte i l’espai' }))

    expect(await screen.findByText('12 / 50 preguntes aquest mes')).toBeInTheDocument()
    expect(localStorage.getItem(TOKEN_STORAGE_KEY)).toBe('new-token')
    expect(fetchMock.mock.calls[0][0]).toBe('/api/auth/register')
  })

  it('restores the stored workspace on login and uses it for chat', async () => {
    localStorage.setItem(WORKSPACE_STORAGE_KEY, 'w2')
    const user = userEvent.setup()
    const fetchMock = mockApi((url) => {
      if (url === '/api/auth/login')
        return jsonResponse({
          token: 'login-token',
          user: USER,
          workspaces: [WORKSPACE_1, WORKSPACE_2],
        })
      if (url === '/api/workspaces/w2/usage') return jsonResponse(USAGE_2)
      if (url === '/api/chat')
        return jsonResponse({
          answer: 'Resposta al laboratori',
          citations: [],
          evidence_kinds: [],
          disclaimer: 'Això no és consell mèdic.',
          conversation_id: 'conv-login',
        })
      throw new Error(`Unexpected request: ${url}`)
    })

    render(<App />)
    await user.type(screen.getByLabelText('Correu electrònic'), 'aina@example.cat')
    await user.type(screen.getByLabelText(/Contrasenya/), 'password123')
    await user.click(screen.getByRole('button', { name: 'Inicia la sessió' }))

    expect(await screen.findByText('3 / 1000 preguntes aquest mes')).toBeInTheDocument()
    expect(screen.getByLabelText('Espai de treball')).toHaveValue('w2')
    await user.click(screen.getByRole('button', { name: 'Quina proteïna he de menjar al dia?' }))
    expect(await screen.findByText('Resposta al laboratori')).toBeInTheDocument()

    const chatCall = fetchMock.mock.calls.find(([url]) => url === '/api/chat')
    expect(JSON.parse(String(chatCall?.[1]?.body))).toEqual({
      question: 'Quina proteïna he de menjar al dia?',
      conversation_id: null,
      workspace_id: 'w2',
    })
  })

  it('logs out via POST /api/auth/logout and returns to login', async () => {
    localStorage.setItem(TOKEN_STORAGE_KEY, 'saved-token')
    const user = userEvent.setup()
    const fetchMock = mockApi((url) => {
      if (url === '/api/auth/me') return jsonResponse({ user: USER, workspaces: [WORKSPACE_1] })
      if (url === '/api/workspaces/w1/usage') return jsonResponse(USAGE_1)
      if (url === '/api/auth/logout') return jsonResponse({ ok: true })
      throw new Error(`Unexpected request: ${url}`)
    })

    render(<App />)
    expect(await screen.findByText('12 / 50 preguntes aquest mes')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Tanca la sessió' }))

    expect(await screen.findByRole('tab', { name: 'Inicia la sessió' })).toBeInTheDocument()
    expect(localStorage.getItem(TOKEN_STORAGE_KEY)).toBeNull()
    expect(fetchMock.mock.calls.some(([url]) => url === '/api/auth/logout')).toBe(true)
  })
})

describe('workspace switcher', () => {
  it('only appears with multiple workspaces and reloads usage for the selected one', async () => {
    localStorage.setItem(TOKEN_STORAGE_KEY, 'saved-token')
    const user = userEvent.setup()
    const fetchMock = mockApi((url) => {
      if (url === '/api/auth/me')
        return jsonResponse({ user: USER, workspaces: [WORKSPACE_1, WORKSPACE_2] })
      if (url === '/api/workspaces/w1/usage') return jsonResponse(USAGE_1)
      if (url === '/api/workspaces/w2/usage') return jsonResponse(USAGE_2)
      throw new Error(`Unexpected request: ${url}`)
    })

    render(<App />)
    expect(await screen.findByText('12 / 50 preguntes aquest mes')).toBeInTheDocument()
    const select = screen.getByLabelText('Espai de treball')
    expect(select).toBeInTheDocument()
    await user.selectOptions(select, 'w2')

    expect(await screen.findByText('3 / 1000 preguntes aquest mes')).toBeInTheDocument()
    expect(fetchMock.mock.calls.some(([url]) => url === '/api/workspaces/w2/usage')).toBe(true)
  })

  it('routes chat and follow-ups to the selected workspace after switching', async () => {
    localStorage.setItem(TOKEN_STORAGE_KEY, 'saved-token')
    const user = userEvent.setup()
    const fetchMock = mockApi((url) => {
      if (url === '/api/auth/me')
        return jsonResponse({ user: USER, workspaces: [WORKSPACE_1, WORKSPACE_2] })
      if (url === '/api/workspaces/w1/usage') return jsonResponse(USAGE_1)
      if (url === '/api/workspaces/w2/usage') return jsonResponse(USAGE_2)
      if (url === '/api/chat')
        return jsonResponse({
          answer: 'Resposta del laboratori',
          citations: [],
          evidence_kinds: [],
          disclaimer: 'Això no és consell mèdic.',
          conversation_id: 'conv-w2',
        })
      throw new Error(`Unexpected request: ${url}`)
    })

    render(<App />)
    expect(await screen.findByText('12 / 50 preguntes aquest mes')).toBeInTheDocument()
    await user.selectOptions(screen.getByLabelText('Espai de treball'), 'w2')
    expect(await screen.findByText('3 / 1000 preguntes aquest mes')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Quina proteïna he de menjar al dia?' }))
    expect(await screen.findByText('Resposta del laboratori')).toBeInTheDocument()
    const firstChat = fetchMock.mock.calls.find(([url]) => url === '/api/chat')
    expect(JSON.parse(String(firstChat?.[1]?.body))).toEqual({
      question: 'Quina proteïna he de menjar al dia?',
      conversation_id: null,
      workspace_id: 'w2',
    })

    await user.type(screen.getByLabelText('La teva pregunta'), 'I els greixos?')
    await user.click(screen.getByRole('button', { name: 'Enviar' }))
    await waitFor(() => {
      const calls = fetchMock.mock.calls.filter(([url]) => url === '/api/chat')
      expect(calls).toHaveLength(2)
      expect(JSON.parse(String(calls[1][1]?.body))).toEqual({
        question: 'I els greixos?',
        conversation_id: 'conv-w2',
        workspace_id: 'w2',
      })
    })
  })

  it('is hidden for a single workspace', async () => {
    localStorage.setItem(TOKEN_STORAGE_KEY, 'saved-token')
    mockApi((url) => {
      if (url === '/api/auth/me') return jsonResponse({ user: USER, workspaces: [WORKSPACE_1] })
      if (url === '/api/workspaces/w1/usage') return jsonResponse(USAGE_1)
      throw new Error(`Unexpected request: ${url}`)
    })

    render(<App />)
    expect(await screen.findByText('12 / 50 preguntes aquest mes')).toBeInTheDocument()
    expect(screen.queryByLabelText('Espai de treball')).not.toBeInTheDocument()
  })
})

describe('chat experience', () => {
  const chatResponse = {
    answer: 'La proteïna recomanada varia segons el teu pes.',
    citations: [
      {
        kind: 'pubmed',
        title: 'Estudi sobre proteïna',
        source: 'PubMed',
        url: 'https://pubmed.ncbi.nlm.nih.gov/12345/',
        reference: 'PMID: 12345',
      },
      {
        kind: 'social_media',
        title: 'Vídeo d’un creador',
        source: 'Xarxes',
        url: 'javascript:alert(1)',
      },
    ],
    evidence_kinds: ['pubmed', 'social_media'],
    disclaimer: 'Això no és consell mèdic.',
    conversation_id: 'conv-1',
  }

  it('sends questions with Bearer token, keeps follow-up conversation_id, renders badges/citations and safe links', async () => {
    localStorage.setItem(TOKEN_STORAGE_KEY, 'saved-token')
    const user = userEvent.setup()
    const fetchMock = mockApi((url) => {
      if (url === '/api/auth/me') return jsonResponse({ user: USER, workspaces: [WORKSPACE_1] })
      if (url === '/api/workspaces/w1/usage') return jsonResponse(USAGE_1)
      if (url === '/api/chat') return jsonResponse(chatResponse)
      throw new Error(`Unexpected request: ${url}`)
    })

    render(<App />)
    expect(await screen.findByText('12 / 50 preguntes aquest mes')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Quina proteïna he de menjar al dia?' }))
    expect(await screen.findByText(chatResponse.answer)).toBeInTheDocument()
    expect(screen.getAllByText('PubMed').length).toBeGreaterThan(0)
    expect(screen.getAllByText('Xarxes socials').length).toBeGreaterThan(0)
    expect(screen.getByRole('link', { name: 'Estudi sobre proteïna' })).toHaveAttribute(
      'href',
      'https://pubmed.ncbi.nlm.nih.gov/12345/',
    )
    expect(screen.queryByRole('link', { name: 'Vídeo d’un creador' })).not.toBeInTheDocument()

    const firstChatCall = fetchMock.mock.calls.find(([url]) => url === '/api/chat')
    expect(firstChatCall?.[1]?.headers).toEqual({
      'Content-Type': 'application/json',
      Authorization: 'Bearer saved-token',
    })
    expect(JSON.parse(String(firstChatCall?.[1]?.body))).toEqual({
      question: 'Quina proteïna he de menjar al dia?',
      conversation_id: null,
      workspace_id: 'w1',
    })

    await user.type(screen.getByLabelText('La teva pregunta'), 'I els greixos?')
    await user.click(screen.getByRole('button', { name: 'Enviar' }))
    await waitFor(() => {
      const calls = fetchMock.mock.calls.filter(([url]) => url === '/api/chat')
      expect(calls).toHaveLength(2)
      expect(JSON.parse(String(calls[1][1]?.body))).toEqual({
        question: 'I els greixos?',
        conversation_id: 'conv-1',
        workspace_id: 'w1',
      })
    })

    await user.click(screen.getByRole('button', { name: 'Nova conversa' }))
    expect(screen.queryByText(chatResponse.answer)).not.toBeInTheDocument()
  })

  it('shows a quota-exceeded message on 429', async () => {
    localStorage.setItem(TOKEN_STORAGE_KEY, 'saved-token')
    const user = userEvent.setup()
    mockApi((url) => {
      if (url === '/api/auth/me') return jsonResponse({ user: USER, workspaces: [WORKSPACE_1] })
      if (url === '/api/workspaces/w1/usage') return jsonResponse(USAGE_1)
      if (url === '/api/chat')
        return jsonResponse({ detail: 'Has superat el límit de 50 preguntes' }, 429)
      throw new Error(`Unexpected request: ${url}`)
    })

    render(<App />)
    expect(await screen.findByText('12 / 50 preguntes aquest mes')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Quins carbohidrats és millor evitar?' }))

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent("Has assolit el límit de preguntes d'aquest mes")
    expect(alert).toHaveTextContent('Has superat el límit de 50 preguntes')
  })

  it('clears the session and shows login when the API returns 401', async () => {
    localStorage.setItem(TOKEN_STORAGE_KEY, 'saved-token')
    const user = userEvent.setup()
    mockApi((url) => {
      if (url === '/api/auth/me') return jsonResponse({ user: USER, workspaces: [WORKSPACE_1] })
      if (url === '/api/workspaces/w1/usage') return jsonResponse(USAGE_1)
      if (url === '/api/chat') return jsonResponse({ detail: 'Sessió caducada' }, 401)
      throw new Error(`Unexpected request: ${url}`)
    })

    render(<App />)
    expect(await screen.findByText('12 / 50 preguntes aquest mes')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Quina proteïna he de menjar al dia?' }))

    expect(await screen.findByRole('tab', { name: 'Inicia la sessió' })).toBeInTheDocument()
    expect(localStorage.getItem(TOKEN_STORAGE_KEY)).toBeNull()
  })

  it('disables sending when the workspace quota is exhausted', async () => {
    localStorage.setItem(TOKEN_STORAGE_KEY, 'saved-token')
    mockApi((url) => {
      if (url === '/api/auth/me') return jsonResponse({ user: USER, workspaces: [WORKSPACE_1] })
      if (url === '/api/workspaces/w1/usage')
        return jsonResponse({ ...USAGE_1, query_count: 50, remaining: 0 })
      throw new Error(`Unexpected request: ${url}`)
    })

    render(<App />)
    expect(await screen.findByText(/50 \/ 50 preguntes aquest mes/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Enviar' })).toBeDisabled()
    expect(within(screen.getByRole('button', { name: 'Enviar' })).getByText('Enviar')).toBeVisible()
  })
})

describe('guest mode', () => {
  const GUEST_USER = {
    id: 'guest-1',
    email: 'guest@public.nutrition-rag.local',
    display_name: 'Convidat',
    is_guest: true,
  }
  const GUEST_WORKSPACE = {
    id: 'guest-w',
    name: 'Public guest',
    slug: 'public-guest',
    plan: 'free',
    monthly_query_limit: 10,
    role: 'member',
  }

  it('enters guest mode without registration, shows shared quota and lets guests upgrade', async () => {
    const user = userEvent.setup()
    const fetchMock = mockApi((url) => {
      if (url === '/api/auth/guest')
        return jsonResponse({ token: 'guest-token', user: GUEST_USER, workspaces: [GUEST_WORKSPACE] })
      if (url === '/api/workspaces/guest-w/usage')
        return jsonResponse({
          workspace_id: 'guest-w',
          plan: 'free',
          period: '2026-12',
          query_count: 3,
          monthly_query_limit: 10,
          remaining: 7,
        })
      if (url === '/api/chat')
        return jsonResponse({
          answer: 'Resposta de convidat',
          citations: [],
          evidence_kinds: [],
          disclaimer: 'Això no és consell mèdic.',
          conversation_id: 'conv-guest',
        })
      throw new Error(`Unexpected request: ${url}`)
    })

    render(<App />)
    await user.click(screen.getByRole('button', { name: 'Continua com a convidat' }))

    expect(await screen.findByText('3 / 10 preguntes aquest mes')).toBeInTheDocument()
    expect(screen.getByText('Convidat')).toBeInTheDocument()
    expect(screen.getByText(/Límit compartit entre tots els convidats/)).toBeInTheDocument()
    expect(localStorage.getItem(TOKEN_STORAGE_KEY)).toBe('guest-token')

    await user.click(screen.getByRole('button', { name: 'Quina proteïna he de menjar al dia?' }))
    expect(await screen.findByText('Resposta de convidat')).toBeInTheDocument()
    const chatCall = fetchMock.mock.calls.find(([url]) => url === '/api/chat')
    expect(chatCall?.[1]?.headers).toEqual({
      'Content-Type': 'application/json',
      Authorization: 'Bearer guest-token',
    })

    await user.click(screen.getByRole('button', { name: 'Crea un compte' }))
    expect(await screen.findByRole('tab', { name: 'Crea un compte' })).toHaveAttribute(
      'aria-selected',
      'true',
    )
    expect(localStorage.getItem(TOKEN_STORAGE_KEY)).toBeNull()
  })
})
