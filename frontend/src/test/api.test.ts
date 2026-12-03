import { afterEach, describe, expect, it, vi } from 'vitest'
import { api, ApiError, getToken, inr, parseSse, setToken } from '../api'
import { mockFetch } from './helpers'

afterEach(() => {
  vi.unstubAllGlobals()
  localStorage.clear()
})

describe('parseSse', () => {
  it('parses complete events and keeps the unfinished rest', () => {
    const seen: [string, unknown][] = []
    const rest = parseSse('event: leaderboard\ndata: [1]\n\n: keep-alive\n\nevent: x\ndata: {"a"', (e, d) => seen.push([e, d]))
    expect(seen).toEqual([['leaderboard', [1]]])
    expect(rest).toBe('event: x\ndata: {"a"')
  })

  it('ignores malformed data and messages without data', () => {
    const seen: unknown[] = []
    parseSse('event: a\ndata: not-json\n\nevent: b\n\n', (_e, d) => seen.push(d))
    expect(seen).toEqual([])
  })
})

describe('api', () => {
  it('sends the token and JSON body', async () => {
    setToken('tok')
    const calls = mockFetch({ 'POST /things': { ok: true } })
    await api('/things', { body: { a: 1 } })
    expect(calls[0].headers.Authorization).toBe('Bearer tok')
    expect(calls[0].body).toEqual({ a: 1 })
  })

  it('shows the first validation message in plain words', async () => {
    mockFetch({ 'POST /auth/register': { status: 422, body: { detail: [{ msg: 'Value error, You must be at least 13 to join' }] } } })
    await expect(api('/auth/register', { body: {} })).rejects.toThrow('You must be at least 13 to join')
  })

  it('forgets the token on 401', async () => {
    setToken('old')
    mockFetch({ 'GET /auth/me': { status: 401, body: {} } })
    await expect(api('/auth/me')).rejects.toBeInstanceOf(ApiError)
    expect(getToken()).toBeNull()
  })

  it('returns undefined for 204', async () => {
    mockFetch({ 'PUT /resources/1/done': { status: 204 } })
    await expect(api('/resources/1/done', { method: 'PUT' })).resolves.toBeUndefined()
  })

  it('formats rupees the Indian way', () => {
    expect(inr(499)).toBe('₹499')
    expect(inr(100000)).toBe('₹1,00,000')
  })
})
