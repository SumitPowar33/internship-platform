import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { setToken } from '../api'
import { AdminContent, AdminEnrollments, AdminQuizzes, AdminUsers } from '../pages/AdminPages'
import { mockFetch, renderAt } from './helpers'

afterEach(() => {
  vi.unstubAllGlobals()
  localStorage.clear()
})

const admin = { id: 9, name: 'Sumit', email: 'a@x.com', role: 'admin' }
const enrollment = { id: 4, status: 'pending_payment', track_slug: 'python', track_title: 'Python Development', months: 3,
  price_inr: 499, total_weeks: 12, start_date: null, current_week: 0, mentor_name: null }

describe('Admin enrolments', () => {
  it('confirms payment and assigns a mentor', async () => {
    setToken('t')
    const calls = mockFetch({
      'GET /auth/me': admin,
      'GET /admin/enrollments': [enrollment],
      'GET /admin/users': [{ id: 3, name: 'Rahul K', email: 'r@x.com', role: 'mentor', is_active: true }],
      'POST /admin/enrollments/4/activate': { ...enrollment, status: 'active' },
      'POST /admin/enrollments/4/assign-mentor': { ...enrollment, mentor_name: 'Rahul K' },
    })
    renderAt('/admin/enrollments', '/admin/enrollments', <AdminEnrollments />)
    await userEvent.selectOptions(await screen.findByLabelText('Assign mentor for enrolment 4'), '3')
    await waitFor(() => expect(calls.find((c) => c.path === '/admin/enrollments/4/assign-mentor')?.body).toEqual({ mentor_id: 3 }))
    await userEvent.click(screen.getByRole('button', { name: 'Confirm payment' }))
    expect(await screen.findByText('Payment confirmed and program started.')).toBeInTheDocument()
  })
})

describe('Admin users', () => {
  it('creates a mentor and cannot create students', async () => {
    setToken('t')
    const calls = mockFetch({ 'GET /auth/me': admin, 'GET /admin/users': [], 'POST /admin/users': { id: 5 } })
    renderAt('/admin/users', '/admin/users', <AdminUsers />)
    const role = await screen.findByLabelText('Role', { selector: '#urole' })
    expect([...(role as HTMLSelectElement).options].map((o) => o.value)).toEqual(['mentor', 'admin'])
    await userEvent.type(screen.getByLabelText('Name'), 'Rahul K')
    await userEvent.type(screen.getByLabelText('Email'), 'r@x.com')
    await userEvent.type(screen.getByLabelText('Temporary password'), 'MentorPass12')
    await userEvent.click(screen.getByRole('button', { name: 'Create account' }))
    await waitFor(() => expect(calls.find((c) => c.method === 'POST')?.body).toEqual({ name: 'Rahul K', email: 'r@x.com', role: 'mentor', password: 'MentorPass12' }))
    expect(await screen.findByText('Mentor account created.')).toBeInTheDocument()
  })
})

describe('Admin content', () => {
  it('shows AI drafts with the answer and approves one', async () => {
    setToken('t')
    const calls = mockFetch({
      'GET /auth/me': admin,
      'GET /admin/tracks': [{ id: 1, slug: 'python', title: 'Python Development', summary: '', is_active: true }],
      'GET /tracks/python': { programs: [{ id: 2, months: 3, price_inr: 499, total_weeks: 12 }] },
      'GET /admin/programs/2/tasks': [{ id: 7, week_no: 1, title: 'Guessing game', brief: 'Write a game.', deliverables: '' }],
      'GET /admin/tracks/python/questions': [{ id: 11, text: 'What is len([1,2])?', options: ['1', '2', '3', '4'], correct_index: 1, difficulty: 1, status: 'draft' }],
      'POST /admin/questions/11/approve': { id: 11, status: 'approved' },
    })
    renderAt('/admin/content', '/admin/content', <AdminContent />)
    expect(await screen.findByText('Week 1:')).toBeInTheDocument()
    expect(await screen.findByText('2 ✓ correct')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Approve' }))
    await waitFor(() => expect(calls.some((c) => c.path === '/admin/questions/11/approve')).toBe(true))
  })
})

describe('Admin quizzes', () => {
  it('builds a free quiz with times in UTC and no fee field', async () => {
    setToken('t')
    const calls = mockFetch({ 'GET /auth/me': admin, 'GET /admin/quizzes': [], 'POST /admin/quizzes': { id: 1 } })
    renderAt('/admin/quizzes', '/admin/quizzes', <AdminQuizzes />)
    await userEvent.type(await screen.findByLabelText('Title'), 'Friday quiz')
    await userEvent.type(screen.getByLabelText('Starts'), '2026-12-11T18:00')
    await userEvent.type(screen.getByLabelText('Ends'), '2026-12-11T19:00')
    await userEvent.type(screen.getByLabelText('Question'), 'Which tag makes a link?')
    for (const [i, v] of ['<a>', '<p>', '<b>', '<i>'].entries()) await userEvent.type(screen.getByLabelText(`Option ${i + 1}`), v)
    await userEvent.click(screen.getByRole('button', { name: 'Save quiz' }))
    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && c.path === '/admin/quizzes')).toBe(true))
    const body = calls.find((c) => c.method === 'POST')!.body as Record<string, unknown>
    expect(String(body.starts_at)).toMatch(/Z$/)
    expect(Object.keys(body).some((k) => k.includes('fee') || k.includes('price'))).toBe(false)
    expect((body.questions as { options: string[] }[])[0].options).toEqual(['<a>', '<p>', '<b>', '<i>'])
  })
})
