import { render } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import type { ReactElement } from 'react'
import { vi } from 'vitest'
import { AuthProvider } from '../auth'

type Handler = (url: string, init?: RequestInit) => { status?: number; body?: unknown } | undefined

/** Replace fetch: `routes` maps "METHOD /path" (path after /api) to a reply. */
export function mockFetch(routes: Record<string, unknown | Handler>) {
  const calls: { method: string; path: string; body: unknown; headers: Record<string, string> }[] = []
  const fn = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    const method = (init?.method ?? 'GET').toUpperCase()
    const path = url.replace(/^\/api/, '').split('?')[0]
    const body = init?.body ? JSON.parse(String(init.body)) : undefined
    calls.push({ method, path, body, headers: (init?.headers ?? {}) as Record<string, string> })
    const route = routes[`${method} ${path}`] ?? routes[`${method} ${url.replace(/^\/api/, '')}`]
    const isReply = typeof route === 'object' && route !== null && !Array.isArray(route) && typeof (route as { status?: unknown }).status === 'number'
    const reply = typeof route === 'function'
      ? (route as Handler)(url, init)
      : route === undefined ? undefined : isReply ? (route as { status: number; body?: unknown }) : { body: route }
    if (!reply) return new Response(JSON.stringify({ detail: 'Not found' }), { status: 404 })
    if (reply.status === 204) return new Response(null, { status: 204 })
    return new Response(JSON.stringify(reply.body ?? {}), { status: reply.status ?? 200, headers: { 'Content-Type': 'application/json' } })
  })
  vi.stubGlobal('fetch', fn)
  return calls
}

export function renderAt(path: string, routePattern: string, element: ReactElement) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AuthProvider>
        <Routes>
          <Route path={routePattern} element={element} />
          <Route path="*" element={<p>other page</p>} />
        </Routes>
      </AuthProvider>
    </MemoryRouter>,
  )
}
