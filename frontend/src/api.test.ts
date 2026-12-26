import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  ApiError,
  QUOTA_EXCEEDED_MESSAGE,
  TOKEN_STORAGE_KEY,
  UNAUTHORIZED_EVENT,
  api,
  clearToken,
  getToken,
  setToken,
  setUnauthorizedHandler,
} from './api'

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

const fetchMock = vi.fn<typeof fetch>()

beforeEach(() => {
  localStorage.clear()
  fetchMock.mockReset()
  vi.stubGlobal('fetch', fetchMock)
  setUnauthorizedHandler(null)
})

afterEach(() => {
  vi.unstubAllGlobals()
  vi.unstubAllEnvs()
  setUnauthorizedHandler(null)
})

describe('token storage', () => {
  it('stores, reads and clears the bearer token', () => {
    expect(getToken()).toBeNull()
    setToken('abc.def')
    expect(getToken()).toBe('abc.def')
    expect(localStorage.getItem(TOKEN_STORAGE_KEY)).toBe('abc.def')
    clearToken()
    expect(getToken()).toBeNull()
  })
})

describe('api auth', () => {
  it('registers without auth header and stores the token', async () => {
    fetchMock.mockResolvedValueOnce(
      jsonResponse(
        {
          token: 'reg-token',
          user: { id: 'u1', email: 'a@b.cat', display_name: 'Aina' },
          workspace: {
            id: 'w1',
            name: 'Espai A',
            slug: 'espai-a',
            plan: 'free',
            monthly_query_limit: 50,
          },
        },
        201,
      ),
    )

    const result = await api.register({
      email: 'a@b.cat',
      password: 'password123',
      display_name: 'Aina',
      workspace_name: 'Espai A',
    })

    expect(result.token).toBe('reg-token')
    expect(getToken()).toBe('reg-token')
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('/api/auth/register')
    expect(init?.method).toBe('POST')
    expect(init?.headers).toEqual({ 'Content-Type': 'application/json' })
    expect(JSON.parse(String(init?.body))).toEqual({
      email: 'a@b.cat',
      password: 'password123',
      display_name: 'Aina',
      workspace_name: 'Espai A',
    })
  })

  it('logs in, stores token, and injects Bearer header on authenticated requests', async () => {
    fetchMock.mockResolvedValueOnce(
      jsonResponse({
        token: 'login-token',
        user: { id: 'u1', email: 'a@b.cat', display_name: 'Aina' },
        workspaces: [],
      }),
    )
    await api.login({ email: 'a@b.cat', password: 'password123' })
    expect(getToken()).toBe('login-token')

    fetchMock.mockResolvedValueOnce(
      jsonResponse({
        user: { id: 'u1', email: 'a@b.cat', display_name: 'Aina' },
        workspaces: [],
      }),
    )
    await api.getMe()

    const [url, init] = fetchMock.mock.calls[1]
    expect(url).toBe('/api/auth/me')
    expect(init?.headers).toEqual({ Authorization: 'Bearer login-token' })
  })

  it('starts a guest session without auth header and stores the token', async () => {
    fetchMock.mockResolvedValueOnce(
      jsonResponse({
        token: 'guest-token',
        user: {
          id: 'guest-1',
          email: 'guest@public.nutrition-rag.local',
          display_name: 'Convidat',
          is_guest: true,
        },
        workspaces: [],
      }),
    )

    const result = await api.guestSession()
    expect(result.user.is_guest).toBe(true)
    expect(getToken()).toBe('guest-token')
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('/api/auth/guest')
    expect(init?.method).toBe('POST')
    expect(init?.headers).toEqual({})
  })

  it('clears local token on logout even when the server call fails', async () => {
    setToken('to-revoke')
    fetchMock.mockRejectedValueOnce(new TypeError('network down'))
    await expect(api.logout()).rejects.toThrow(TypeError)
    expect(getToken()).toBeNull()
  })

  it('clears session and notifies listeners on 401', async () => {
    setToken('expired-token')
    const onUnauthorized = vi.fn()
    const eventListener = vi.fn()
    setUnauthorizedHandler(onUnauthorized)
    window.addEventListener(UNAUTHORIZED_EVENT, eventListener)
    fetchMock.mockResolvedValueOnce(jsonResponse({ detail: 'Token invàlid' }, 401))

    await expect(api.getMe()).rejects.toMatchObject({
      status: 401,
      isUnauthorized: true,
      detail: 'Token invàlid',
    })
    expect(getToken()).toBeNull()
    expect(onUnauthorized).toHaveBeenCalledTimes(1)
    expect(eventListener).toHaveBeenCalledTimes(1)
    window.removeEventListener(UNAUTHORIZED_EVENT, eventListener)
  })

  it('exposes a clear quota message on 429 without clearing the session', async () => {
    setToken('valid-token')
    fetchMock.mockResolvedValueOnce(
      jsonResponse({ detail: 'Monthly query limit of 50 reached' }, 429),
    )

    let caught: unknown
    try {
      await api.chat({ question: 'Quina proteïna?' })
    } catch (error) {
      caught = error
    }

    expect(caught).toBeInstanceOf(ApiError)
    const err = caught as ApiError
    expect(err.status).toBe(429)
    expect(err.isQuotaExceeded).toBe(true)
    expect(err.message).toContain(QUOTA_EXCEEDED_MESSAGE)
    expect(err.message).toContain('Monthly query limit of 50 reached')
    expect(getToken()).toBe('valid-token')
  })

  it('uses VITE_API_BASE_URL and strips trailing slashes', async () => {
    vi.stubEnv('VITE_API_BASE_URL', 'https://api.example.com/')
    setToken('t')
    fetchMock.mockResolvedValueOnce(jsonResponse({ query_count: 12, monthly_query_limit: 50 }))
    await api.getWorkspaceUsage('w1')
    expect(fetchMock.mock.calls[0][0]).toBe('https://api.example.com/api/workspaces/w1/usage')
  })
})

describe('api chat and conversations', () => {
  it('keeps the existing chat request/response shape and sends the token', async () => {
    setToken('chat-token')
    const payload = {
      answer: 'La proteïna depèn del pes corporal.',
      citations: [
        {
          kind: 'pubmed',
          title: 'Protein intake study',
          source: 'PubMed',
          url: 'https://pubmed.ncbi.nlm.nih.gov/123/',
          reference: 'PMID: 123',
        },
      ],
      evidence_kinds: ['pubmed'],
      disclaimer: 'Not medical advice',
      conversation_id: 'conv-42',
    }
    fetchMock.mockResolvedValueOnce(jsonResponse(payload))

    const result = await api.chat({ question: 'Quina proteïna?', conversation_id: 'conv-42' })
    expect(result).toEqual(payload)
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('/api/chat')
    expect(init?.headers).toEqual({
      'Content-Type': 'application/json',
      Authorization: 'Bearer chat-token',
    })
    expect(JSON.parse(String(init?.body))).toEqual({
      question: 'Quina proteïna?',
      conversation_id: 'conv-42',
    })
  })

  it('includes workspace_id in chat requests when supplied', async () => {
    setToken('chat-token')
    fetchMock.mockResolvedValueOnce(
      jsonResponse({
        answer: 'Resposta',
        citations: [],
        evidence_kinds: [],
        disclaimer: 'Not medical advice',
        conversation_id: 'conv-9',
      }),
    )

    await api.chat({ question: 'I els greixos?', workspace_id: 'ws-2' })

    expect(JSON.parse(String(fetchMock.mock.calls[0][1]?.body))).toEqual({
      question: 'I els greixos?',
      conversation_id: null,
      workspace_id: 'ws-2',
    })
  })

  it('reads conversation history and workspace usage', async () => {
    setToken('t')
    fetchMock.mockResolvedValueOnce(
      jsonResponse({
        conversation_id: 'conv-1',
        messages: [{ role: 'user', content: 'Hola', citations: [] }],
      }),
    )
    fetchMock.mockResolvedValueOnce(
      jsonResponse({
        workspace_id: 'ws-1',
        plan: 'free',
        period: '2026-12',
        query_count: 12,
        monthly_query_limit: 50,
        remaining: 38,
      }),
    )

    await expect(api.getConversation('conv-1')).resolves.toMatchObject({ conversation_id: 'conv-1' })
    await expect(api.getWorkspaceUsage('ws-1')).resolves.toMatchObject({ query_count: 12 })
    expect(fetchMock.mock.calls[0][0]).toBe('/api/conversations/conv-1')
    expect(fetchMock.mock.calls[1][0]).toBe('/api/workspaces/ws-1/usage')
  })

  it('surfaces FastAPI error details', async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse({ detail: 'Workspace no trobat' }, 404))
    await expect(api.getWorkspaceUsage('missing')).rejects.toMatchObject({
      status: 404,
      detail: 'Workspace no trobat',
    })
  })
})
