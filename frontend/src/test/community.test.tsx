import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { Forum, ForumQuestion, LiveClasses } from '../pages/Community'
import { mockFetch, renderAt } from './helpers'

afterEach(() => vi.unstubAllGlobals())

const me = { name: 'Priya D.', role: 'student', is_me: true }
const other = { name: 'Rahul K.', role: 'student', is_me: false }
const enrollments = [{ id: 1, status: 'active', track_slug: 'python', track_title: 'Python', months: 3, price_inr: 0, total_weeks: 12, start_date: null, current_week: 2, mentor_name: null }]

describe('Doubt forum', () => {
  it('lists, sorts and asks a question', async () => {
    const calls = mockFetch({
      'GET /enrollments/me': enrollments,
      'GET /forum/questions': [{ id: 3, track_slug: 'python', week_no: 2, title: 'CSV header breaks my loop', author: other,
        created_at: '2026-12-02T10:00:00Z', votes: 2, my_vote: false, answers: 1, answered: true }],
      'POST /forum/questions': { id: 4 },
    })
    renderAt('/forum', '/forum', <Forum />)
    expect(await screen.findByRole('link', { name: /CSV header breaks my loop/ })).toHaveAttribute('href', '/forum/3')
    expect(screen.getByText('Answered')).toBeInTheDocument()
    const fetchMock = vi.mocked(fetch)
    await userEvent.click(screen.getByRole('button', { name: 'Unanswered' }))
    expect(fetchMock.mock.calls.some(([url]) => String(url).includes('sort=unanswered'))).toBe(true)
    await userEvent.click(screen.getByRole('button', { name: 'Ask a question' }))
    await userEvent.type(screen.getByLabelText('Your question'), 'Why is my list empty?')
    await userEvent.type(screen.getByLabelText(/Details/), 'I append inside the loop but it stays empty.')
    await userEvent.type(screen.getByLabelText(/Week/), '2')
    await userEvent.click(screen.getByRole('button', { name: 'Post question' }))
    const post = calls.find((c) => c.method === 'POST')!
    expect(post.body).toEqual({ track_slug: 'python', title: 'Why is my list empty?', body: 'I append inside the loop but it stays empty.', week_no: 2 })
  })

  it('tells students without a started program', async () => {
    mockFetch({ 'GET /enrollments/me': [] })
    renderAt('/forum', '/forum', <Forum />)
    expect(await screen.findByText(/opens once your program has started/)).toBeInTheDocument()
  })

  it('question page: upvote, answer and mark an answer', async () => {
    const q = { id: 3, track_slug: 'python', week_no: null, title: 'CSV header', author: me, created_at: '2026-12-02T10:00:00Z',
      votes: 0, my_vote: false, answers: 1, answered: false, body: 'It breaks.', can_accept: true,
      answer_list: [{ id: 9, body: 'Use DictReader.', author: { name: 'R. Kulkarni', role: 'mentor', is_me: false }, created_at: '2026-12-02T11:00:00Z', votes: 1, my_vote: false, accepted: false }] }
    const calls = mockFetch({
      'GET /forum/questions/3': q,
      'PUT /forum/answers/9/vote': { status: 204 },
      'POST /forum/questions/3/accept': { ...q, answered: true, answer_list: [{ ...q.answer_list[0], accepted: true }] },
      'POST /forum/questions/3/answers': { ...q, answer_list: [...q.answer_list, { id: 10, body: 'Thanks!', author: me, created_at: '2026-12-02T12:00:00Z', votes: 0, my_vote: false, accepted: false }] },
    })
    renderAt('/forum/3', '/forum/:questionId', <ForumQuestion />)
    expect(await screen.findByText('R. Kulkarni · Mentor')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Upvote, 0 votes' })).toBeDisabled()  // own question
    await userEvent.click(screen.getByRole('button', { name: 'Upvote, 1 vote' }))
    expect(calls.some((c) => c.method === 'PUT' && c.path === '/forum/answers/9/vote')).toBe(true)
    await userEvent.click(screen.getByRole('button', { name: 'Mark as answer' }))
    expect(await screen.findByText('Accepted answer')).toBeInTheDocument()
    await userEvent.type(screen.getByLabelText('Your answer'), 'Thanks!')
    await userEvent.click(screen.getByRole('button', { name: 'Post answer' }))
    expect(await screen.findByText('Thanks!')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Hide' })).not.toBeInTheDocument()
  })
})

describe('Live classes', () => {
  it('shows join only when the room is open', async () => {
    mockFetch({ 'GET /live-classes': [
      { id: 1, track_slug: 'python', track_title: 'Python', title: 'Debugging live', description: 'Bring your errors', starts_at: '2026-12-03T12:30:00Z',
        ends_at: '2026-12-03T13:30:00Z', minutes: 60, host_name: 'R. Kulkarni', state: 'open', join_url: 'https://meet.google.com/abc' },
      { id: 2, track_slug: 'python', track_title: 'Python', title: 'Git basics', description: '', starts_at: '2026-12-10T12:30:00Z',
        ends_at: '2026-12-10T13:30:00Z', minutes: 60, host_name: null, state: 'upcoming', join_url: null },
    ] })
    renderAt('/live', '/live', <LiveClasses />)
    expect(await screen.findByText('Live now')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Join class' })).toHaveAttribute('href', 'https://meet.google.com/abc')
    expect(screen.getAllByRole('link')).toHaveLength(1)
    expect(screen.queryByRole('button', { name: 'Schedule a class' })).not.toBeInTheDocument()
  })
})
