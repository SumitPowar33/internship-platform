// Small typed client for the InternForge API.
// The access token is kept in localStorage for the MVP; R2 moves to httpOnly cookies + refresh tokens
// (docs/02-system-design.md section 5).

const TOKEN_KEY = 'if_token'

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

export function getToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY)
  } catch {
    return null
  }
}

export function setToken(token: string | null): void {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token)
    else localStorage.removeItem(TOKEN_KEY)
  } catch {
    /* private mode: stay signed in for this tab only */
  }
}

function errorMessage(status: number, body: unknown): string {
  const detail = (body as { detail?: unknown } | null)?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail) && detail.length) {
    const first = detail[0] as { msg?: string }
    return (first.msg ?? 'Please check the form').replace(/^Value error, /, '')
  }
  if (status === 401) return 'Please sign in again'
  if (status >= 500) return 'Something went wrong on our side. Please try again.'
  return 'Request failed'
}

export async function api<T>(path: string, options: { method?: string; body?: unknown; signal?: AbortSignal } = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: 'application/json' }
  const token = getToken()
  if (token) headers.Authorization = `Bearer ${token}`
  if (options.body !== undefined) headers['Content-Type'] = 'application/json'
  const res = await fetch(`/api${path}`, {
    method: options.method ?? (options.body !== undefined ? 'POST' : 'GET'),
    headers,
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
    signal: options.signal,
  })
  if (res.status === 204) return undefined as T
  let body: unknown = null
  try {
    body = await res.json()
  } catch {
    body = null
  }
  if (!res.ok) {
    if (res.status === 401) setToken(null)
    throw new ApiError(res.status, errorMessage(res.status, body))
  }
  return body as T
}

/** Read a Server-Sent Events stream with fetch, so the Authorization header can be sent. */
export async function streamEvents(
  path: string,
  onEvent: (event: string, data: unknown) => void,
  signal: AbortSignal,
): Promise<void> {
  const headers: Record<string, string> = { Accept: 'text/event-stream' }
  const token = getToken()
  if (token) headers.Authorization = `Bearer ${token}`
  const res = await fetch(`/api${path}`, { headers, signal })
  if (!res.ok || !res.body) throw new ApiError(res.status, 'Live updates are not available')
  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (done) return
    buffer += decoder.decode(value, { stream: true })
    buffer = parseSse(buffer, onEvent)
  }
}

/** Parse complete SSE messages from `buffer`, call onEvent for each, and return the unfinished rest. */
export function parseSse(buffer: string, onEvent: (event: string, data: unknown) => void): string {
  const parts = buffer.split('\n\n')
  const rest = parts.pop() ?? ''
  for (const part of parts) {
    let event = 'message'
    const data: string[] = []
    for (const line of part.split('\n')) {
      if (line.startsWith(':')) continue
      if (line.startsWith('event:')) event = line.slice(6).trim()
      else if (line.startsWith('data:')) data.push(line.slice(5).trimStart())
    }
    if (!data.length) continue
    try {
      onEvent(event, JSON.parse(data.join('\n')))
    } catch {
      /* ignore malformed messages */
    }
  }
  return rest
}

// ---- shared types (mirror backend schemas) ----
export type User = { id: number; name: string; email: string; role: 'student' | 'mentor' | 'admin' }
export type Program = { id: number; months: number; price_inr: number; total_weeks: number }
export type Track = { slug: string; title: string; summary: string; programs: Program[] }
export type TrackDetail = Track & { curriculum: { week_no: number; title: string }[] }
export type Enrollment = {
  id: number; status: string; track_slug: string; track_title: string; months: number; price_inr: number
  total_weeks: number; start_date: string | null; current_week: number; mentor_name: string | null
}
export type Submission = {
  id: number; task_id: number; url: string; notes: string; status: string; score: number | null
  feedback: string | null; created_at: string; reviewed_at: string | null
}
export type TaskItem = {
  id: number; week_no: number; title: string; unlocked: boolean; brief: string | null
  deliverables: string | null; resources: string | null; latest_submission: Submission | null
  tailored_reason?: string | null
}
export type Certificate = {
  code: string; student_name: string; track_title: string; months: number; program: string
  start_date: string | null; issued_on: string; revoked: boolean; verify_url: string; pdf_url: string; linkedin_url: string
}
export type Notification = { id: number; kind: string; title: string; body: string; link: string; is_read: boolean; created_at: string }
export type LeaderRow = { rank: number; name: string; score: number; time_taken_ms: number }
export type Quiz = {
  id: number; title: string; description: string; prize_text: string; starts_at: string; ends_at: string
  state: 'upcoming' | 'open' | 'closed'; question_count: number; entry: 'free'
}
export type Resource = {
  id: number; track_slug: string; week_no: number | null; kind: string; title: string; url: string
  description: string; minutes: number | null; pages: number | null; done: boolean
}

export const inr = (n: number) => `₹${n.toLocaleString('en-IN')}`
