import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { Stars } from '../components/Stars'
import { ThemeToggle } from '../components/ThemeToggle'
import { AdminRatings, MentorStudentDetail, MentorStudents } from '../pages/MentorStudents'
import { mockFetch, renderAt } from './helpers'

afterEach(() => { vi.unstubAllGlobals(); document.documentElement.removeAttribute('data-theme'); localStorage.clear() })

const row = {
  enrollment_id: 4, student_name: 'Idle Ishaan', track_title: 'Python', status: 'active', current_week: 5, total_weeks: 12,
  approved: 2, waiting_review: 1, average_score: 7.5, streak: 0, last_active: '2026-11-25', days_inactive: 8,
  needs_attention: true, reason: 'No activity for 8 days',
}

describe('Mentor: my students', () => {
  it('lists students and flags the ones who stalled', async () => {
    mockFetch({ 'GET /mentor/students': [row, { ...row, enrollment_id: 5, student_name: 'Busy Bina', needs_attention: false, reason: '', days_inactive: 0, streak: 6 }] })
    renderAt('/mentor/students', '/mentor/students', <MentorStudents />)
    expect(await screen.findByText('1 student needs a check-in.')).toBeInTheDocument()
    const first = screen.getByRole('link', { name: /Idle Ishaan/ })
    expect(first).toHaveAttribute('href', '/mentor/students/4')
    expect(within(first).getByText('No activity for 8 days')).toBeInTheDocument()
    expect(screen.getByText(/Active today · 6-day streak/)).toBeInTheDocument()
  })

  it('shows each week for one student', async () => {
    mockFetch({ 'GET /mentor/students/4': { ...row, weeks: [
      { week_no: 1, title: 'Game', unlocked: true, status: 'approved', attempts: 2, score: 8, viva: 'answered', ai_use: 'some' },
      { week_no: 2, title: 'Files', unlocked: true, status: 'changes_requested', attempts: 1, score: null, viva: null, ai_use: null },
    ] } })
    renderAt('/mentor/students/4', '/mentor/students/:enrollmentId', <MentorStudentDetail />)
    expect(await screen.findByText('8/10')).toBeInTheDocument()
    expect(screen.getByText(/2 attempts · viva done/)).toBeInTheDocument()
    expect(screen.getByText('Changes requested')).toBeInTheDocument()
  })
})

describe('Ratings', () => {
  it('saves a star rating', async () => {
    const calls = mockFetch({ 'PUT /ratings': { kind: 'task', target_id: 9, stars: 4, comment: '' } })
    const onRated = vi.fn()
    renderAt('/x', '/x', <Stars kind="task" id={9} label="How useful was this task?" onRated={onRated} />)
    await userEvent.click(screen.getByLabelText('4 stars'))
    expect(onRated).toHaveBeenCalledWith(4)
    expect(calls.find((c) => c.method === 'PUT')!.body).toEqual({ kind: 'task', target_id: 9, stars: 4, comment: '' })
    expect(screen.getByRole('group', { name: 'How useful was this task?' })).toBeInTheDocument()
  })

  it('admin sees lowest rated first', async () => {
    mockFetch({ 'GET /admin/ratings': [
      { kind: 'task', target_id: 1, title: 'File organiser', track: 'Python', week_no: 3, average: 2, count: 4, low_count: 2, comments: ['Brief unclear'] },
    ] })
    renderAt('/admin/ratings', '/admin/ratings', <AdminRatings />)
    expect(await screen.findByText('2.0 / 5')).toBeInTheDocument()
    expect(screen.getByText(/Task · Python · week 3 · 4 ratings · 2 low/)).toBeInTheDocument()
    expect(screen.getByText('Brief unclear')).toBeInTheDocument()
  })
})

describe('Dark mode', () => {
  it('cycles phone setting, dark, light and remembers the choice', async () => {
    renderAt('/x', '/x', <ThemeToggle />)
    const btn = screen.getByRole('button', { name: /Theme: phone setting/ })
    await userEvent.click(btn)
    expect(document.documentElement.dataset.theme).toBe('dark')
    expect(localStorage.getItem('if-theme')).toBe('dark')
    await userEvent.click(btn)
    expect(document.documentElement.dataset.theme).toBe('light')
    await userEvent.click(btn)
    expect(document.documentElement.hasAttribute('data-theme')).toBe(false)
    expect(localStorage.getItem('if-theme')).toBeNull()
  })
})
