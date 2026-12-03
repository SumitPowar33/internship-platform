import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AdminMentorStats, SecondReviews } from '../pages/MentorStudents'
import { mockFetch, renderAt } from './helpers'

afterEach(() => vi.unstubAllGlobals())

describe('Grading fairness', () => {
  it('mentor scores a blind second review', async () => {
    const calls = mockFetch({
      'GET /mentor/second-reviews': [{ id: 5, track_title: 'Python', week_no: 2, task_title: 'Files', brief: '', url: 'https://github.com/x/y', notes: '' }],
      'POST /mentor/second-reviews/5': { status: 204 },
    })
    renderAt('/q', '/q', <SecondReviews />)
    expect(await screen.findByText('Blind second reviews (1)')).toBeInTheDocument()
    expect(screen.getByText(/don't see the first score or the student/)).toBeInTheDocument()
    await userEvent.type(screen.getByLabelText('Your score (0–10)'), '7')
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))
    expect(calls.find((c) => c.method === 'POST')!.body).toEqual({ score: 7, note: '' })
  })

  it('shows nothing when there are none', async () => {
    mockFetch({ 'GET /mentor/second-reviews': [] })
    const { container } = renderAt('/q', '/q', <SecondReviews />)
    await new Promise((r) => setTimeout(r, 10))
    expect(container.textContent).toBe('')
  })

  it('admin sees lenient mentors', async () => {
    mockFetch({ 'GET /admin/mentor-stats': [{ mentor_id: 1, name: 'R. Kulkarni', reviews: 40, average_score: 8.4, changes_rate: 0.1,
      median_hours: 20, checks_done: 4, average_gap: 2.1, label: 'lenient' }] })
    renderAt('/admin/mentors', '/admin/mentors', <AdminMentorStats />)
    expect(await screen.findByText('lenient')).toBeInTheDocument()
    expect(screen.getByText(/40 reviews · avg 8.4\/10 · 10% changes asked · median 20 h/)).toBeInTheDocument()
    expect(screen.getByText('4 second reviews · gap +2.1')).toBeInTheDocument()
  })
})
