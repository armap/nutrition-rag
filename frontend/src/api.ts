/**
 * Typed client for the Nutrition Research Assistant SaaS API.
 * Mirrors the contract in docs/saas-architecture.md and app/api/schemas.py.
 */

export type EvidenceKind = 'framework' | 'pubmed' | 'expert_opinion' | 'social_media'

export type Citation = {
  kind: EvidenceKind
  title: string
  source: string
  url?: string | null
  reference?: string | null
  note?: string | null
}

export type ChatRequest = {
  question: string
  conversation_id?: string | null
  workspace_id?: string | null
}

export type ChatResponse = {
  answer: string
  citations: Citation[]
  evidence_kinds: EvidenceKind[]
  disclaimer: string
  conversation_id?: string | null
}

export type PublicChatRequest = {
  question: string
  conversation_id?: string | null
  language?: 'ca' | 'es' | 'en' | null
}

export type PublicChatResponse = {
  answer: string
  conversation_id?: string | null
}

export type ConversationMessage = {
  role: string
  content: string
  citations: Citation[]
  created_at?: string | null
}

export type ConversationHistoryResponse = {
  conversation_id: string
  messages: ConversationMessage[]
}

export type Plan = 'free' | 'pro'
export type WorkspaceRole = 'owner' | 'admin' | 'member'

export type User = {
  id: string
  email: string
  display_name: string
  is_guest?: boolean
}

export type Workspace = {
  id: string
  name: string
  slug: string
  plan: Plan
  monthly_query_limit: number
}

export type WorkspaceMembership = Workspace & {
  role: WorkspaceRole
}

export type RegisterRequest = {
  email: string
  password: string
  display_name: string
  workspace_name: string
}

export type RegisterResponse = {
  token: string
  user: User
  workspace: Workspace
}

export type LoginRequest = {
  email: string
  password: string
}

export type LoginResponse = {
  token: string
  user: User
  workspaces: WorkspaceMembership[]
}

export type MeResponse = {
  user: User
  workspaces: WorkspaceMembership[]
}

export type WorkspacesResponse = {
  workspaces: WorkspaceMembership[]
}

export type CreateWorkspaceResponse = {
  workspace: Workspace
  role: WorkspaceRole
}

export type WorkspaceUsage = {
  workspace_id: string
  plan: Plan
  period: string
  query_count: number
  monthly_query_limit: number
  remaining: number
}

export type WorkspaceBilling = {
  plan: Plan
  status: 'active' | 'trialing' | 'inactive'
  query_count: number
  monthly_query_limit: number
  current_period_end?: string | null
}

export const TOKEN_STORAGE_KEY = 'nutrition_rag_token'
export const UNAUTHORIZED_EVENT = 'nutrition-rag:unauthorized'

export const QUOTA_EXCEEDED_MESSAGE =
  "Has assolit el límit de preguntes d'aquest mes. Espera al proper període o canvia de pla per continuar."

export class ApiError extends Error {
  readonly status: number
  readonly detail: string
  readonly isUnauthorized: boolean
  readonly isQuotaExceeded: boolean

  constructor(status: number, detail: string, message?: string) {
    super(message ?? detail)
    this.name = 'ApiError'
    this.status = status
    this.detail = detail
    this.isUnauthorized = status === 401
    this.isQuotaExceeded = status === 429
  }
}

export function getToken(): string | null {
  try {
    return window.localStorage.getItem(TOKEN_STORAGE_KEY)
  } catch {
    return null
  }
}

export function setToken(token: string): void {
  try {
    window.localStorage.setItem(TOKEN_STORAGE_KEY, token)
  } catch {
    // Storage unavailable (e.g. private browsing); session will last until reload.
  }
}

export function clearToken(): void {
  try {
    window.localStorage.removeItem(TOKEN_STORAGE_KEY)
  } catch {
    // Ignore storage failures.
  }
}

type UnauthorizedHandler = () => void
let unauthorizedHandler: UnauthorizedHandler | null = null

/** Allows the UI (or tests) to react to an expired/revoked session. */
export function setUnauthorizedHandler(handler: UnauthorizedHandler | null): void {
  unauthorizedHandler = handler
}

function handleUnauthorized(): void {
  clearToken()
  try {
    window.dispatchEvent(new Event(UNAUTHORIZED_EVENT))
  } catch {
    // No window event target available.
  }
  unauthorizedHandler?.()
}

export function getApiBaseUrl(): string {
  return (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/+$/, '')
}

function extractDetail(payload: unknown): string {
  if (typeof payload === 'string' && payload.trim()) return payload
  if (payload && typeof payload === 'object') {
    const record = payload as Record<string, unknown>
    if (typeof record.detail === 'string' && record.detail.trim()) return record.detail
    if (typeof record.message === 'string' && record.message.trim()) return record.message
    if (typeof record.error === 'string' && record.error.trim()) return record.error
  }
  return ''
}

function quotaMessage(detail: string): string {
  return detail && detail !== QUOTA_EXCEEDED_MESSAGE
    ? `${QUOTA_EXCEEDED_MESSAGE} (${detail})`
    : QUOTA_EXCEEDED_MESSAGE
}

async function request<T>(
  path: string,
  options: { method?: string; body?: unknown; auth?: boolean } = {},
): Promise<T> {
  const { method = 'GET', body, auth = true } = options
  const headers: Record<string, string> = {}
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  if (auth) {
    const token = getToken()
    if (token) headers.Authorization = `Bearer ${token}`
  }

  let response: Response
  try {
    response = await fetch(`${getApiBaseUrl()}${path}`, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    })
  } catch (error) {
    if (error instanceof TypeError) {
      throw new TypeError(
        "No s'ha pogut connectar amb l'API. Comprova que el servidor estigui en marxa al port 8000.",
        { cause: error },
      )
    }
    throw error
  }

  let payload: unknown = null
  const text = await response.text()
  if (text) {
    try {
      payload = JSON.parse(text)
    } catch {
      payload = text
    }
  }

  if (!response.ok) {
    const detail = extractDetail(payload) || `L'API ha retornat l'estat ${response.status}.`
    if (response.status === 401 && auth) handleUnauthorized()
    if (response.status === 429) throw new ApiError(429, detail, quotaMessage(detail))
    throw new ApiError(response.status, detail)
  }

  return payload as T
}

export const api = {
  register(input: RegisterRequest): Promise<RegisterResponse> {
    return request<RegisterResponse>('/api/auth/register', {
      method: 'POST',
      body: input,
      auth: false,
    }).then((data) => {
      setToken(data.token)
      return data
    })
  },

  login(input: LoginRequest): Promise<LoginResponse> {
    return request<LoginResponse>('/api/auth/login', {
      method: 'POST',
      body: input,
      auth: false,
    }).then((data) => {
      setToken(data.token)
      return data
    })
  },

  async logout(): Promise<void> {
    try {
      await request<{ ok: boolean }>('/api/auth/logout', { method: 'POST' })
    } finally {
      clearToken()
    }
  },

  guestSession(): Promise<LoginResponse> {
    return request<LoginResponse>('/api/auth/guest', {
      method: 'POST',
      auth: false,
    }).then((data) => {
      setToken(data.token)
      return data
    })
  },

  getMe(): Promise<MeResponse> {
    return request<MeResponse>('/api/auth/me')
  },

  getWorkspaces(): Promise<WorkspacesResponse> {
    return request<WorkspacesResponse>('/api/workspaces')
  },

  createWorkspace(input: { name: string }): Promise<CreateWorkspaceResponse> {
    return request<CreateWorkspaceResponse>('/api/workspaces', {
      method: 'POST',
      body: input,
    })
  },

  getWorkspaceUsage(workspaceId: string): Promise<WorkspaceUsage> {
    return request<WorkspaceUsage>(
      `/api/workspaces/${encodeURIComponent(workspaceId)}/usage`,
    )
  },

  getWorkspaceBilling(workspaceId: string): Promise<WorkspaceBilling> {
    return request<WorkspaceBilling>(
      `/api/workspaces/${encodeURIComponent(workspaceId)}/billing`,
    )
  },

  chat(input: ChatRequest): Promise<ChatResponse> {
    return request<ChatResponse>('/api/chat', {
      method: 'POST',
      body: {
        question: input.question,
        conversation_id: input.conversation_id ?? null,
        ...(input.workspace_id !== undefined ? { workspace_id: input.workspace_id } : {}),
      },
    })
  },

  publicChat(input: PublicChatRequest): Promise<PublicChatResponse> {
    return request<PublicChatResponse>('/api/public/chat', {
      method: 'POST',
      body: {
        question: input.question,
        conversation_id: input.conversation_id ?? null,
        ...(input.language ? { language: input.language } : {}),
      },
      auth: false,
    })
  },

  getConversation(conversationId: string): Promise<ConversationHistoryResponse> {
    return request<ConversationHistoryResponse>(
      `/api/conversations/${encodeURIComponent(conversationId)}`,
    )
  },
}
