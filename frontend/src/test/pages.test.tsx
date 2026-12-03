import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { setToken } from '../api'
import { Layout } from '../components/Layout'
import { Login, Register } from '../pages/AuthPages'
import { Verify } from '../pages/Public'
import { SkillTest } from '../pages/SkillTest'
import { MentorQueue } from '../pages/Staff'
import { MentorChat } from '../pages/Student'
import { mockFetch, renderAt } from './helpers'

afterEach(() => {
  vi.unstubAllGlobals()
  localStorage.clear()
})

const student = { id: 1, name: 'Priya Deshmukh', email: 'p@x.com', role: 'student' }

describe('Verify page', () => {
  it('shows a valid certificate without private details', async () => {
    mockFetch({
      'GET /public/verify/IF-PY-ABCDEFGH': {
        valid: true, code: 'IF-PY-ABCDEFGH', student_name: 'Priya Deshmukh', track_title: 'Python Development',
        months: 3, program: 'Online Project Training Program', issued_on: '2026-12-03', status: 'valid',
        note: 'It is not a job offer.',
      },
    })
    renderAt('/verify/IF-PY-ABCDEFGH', '/verify/:code', <Verify />)
    expect(await screen.findByText('Valid certificate')).toBeInTheDocument()
    expect(screen.getByText(/Online Project Training Program/)).toBeInTheDocument()
  })

  it('shows the signed work record behind the certificate', async () => {
    const base = {
      valid: true, code: 'IF-PY-ABCDEFGH', student_name: 'Priya', track_title: 'Python', months: 3,
      program: 'Online Project Training Program', issued_on: '2026-12-03', status: 'valid', note: 'n',
      evidence_sha256: 'f'.repeat(64), signing_key_id: '1234abcd1234abcd',
      evidence: { weeks: [
        { week: 1, task: 'Number game', url: 'https://github.com/p/g', commit: 'abcdef1234', mentor_score: 8,
          reviewed_on: null, first_attempt: false, viva: 'answered', ai_use: 'some' },
        { week: 2, task: 'Scores', url: 'https://p.app', commit: null, mentor_score: 9,
          reviewed_on: null, first_attempt: true, viva: null, ai_use: null },
      ] },
    }
    mockFetch({ 'GET /public/verify/IF-PY-ABCDEFGH': { ...base, signature_valid: true } })
    renderAt('/verify/IF-PY-ABCDEFGH', '/verify/:code', <Verify />)
    expect(await screen.findByText(/has not been changed/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Number game' })).toHaveAttribute('href', 'https://github.com/p/g')
    expect(screen.getByText('@abcdef1')).toBeInTheDocument()
    expect(screen.getByText('8/10 (resubmitted)')).toBeInTheDocument()
    expect(screen.getByText('AI helped')).toBeInTheDocument()
    vi.unstubAllGlobals()
    mockFetch({ 'GET /public/verify/IF-PY-TAMPERED': { ...base, code: 'IF-PY-TAMPERED', signature_valid: false } })
    renderAt('/verify/IF-PY-TAMPERED', '/verify/:code', <Verify />)
    expect(await screen.findByText(/Signature does not match/)).toBeInTheDocument()
  })

  it('says so when the ID is unknown', async () => {
    mockFetch({})
    renderAt('/verify/IF-PY-NOPE', '/verify/:code', <Verify />)
    expect(await screen.findByText('No certificate has this ID.')).toBeInTheDocument()
  })
})

describe('Register', () => {
  it('asks for a guardian only for under-18s', async () => {
    mockFetch({})
    renderAt('/register', '/register', <Register />)
    const dob = screen.getByLabelText('Date of birth')
    await userEvent.type(dob, '2000-01-01')
    expect(screen.queryByLabelText('Parent or guardian email')).not.toBeInTheDocument()
    await userEvent.clear(dob)
    const sixteen = new Date()
    sixteen.setFullYear(sixteen.getFullYear() - 16)
    await userEvent.type(dob, sixteen.toISOString().slice(0, 10))
    expect(screen.getByLabelText('Parent or guardian email')).toBeRequired()
  })

  it('blocks under-13s', async () => {
    mockFetch({})
    renderAt('/register', '/register', <Register />)
    const ten = new Date()
    ten.setFullYear(ten.getFullYear() - 10)
    await userEvent.type(screen.getByLabelText('Date of birth'), ten.toISOString().slice(0, 10))
    expect(screen.getByText('You need to be at least 13 to join.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Create account' })).toBeDisabled()
  })
})

describe('Login', () => {
  it('signs in and goes to the safe next page only', async () => {
    const calls = mockFetch({ 'POST /auth/login': { access_token: 't', user: student } })
    renderAt('/login?next=//evil.example', '/login', <Login />)
    await userEvent.type(screen.getByLabelText('Email'), 'p@x.com')
    await userEvent.type(screen.getByLabelText('Password'), 'Passw0rd')
    await userEvent.click(screen.getByRole('button', { name: 'Log in' }))
    expect(await screen.findByText('other page')).toBeInTheDocument()
    expect(calls[0].body).toEqual({ email: 'p@x.com', password: 'Passw0rd' })
    expect(localStorage.getItem('if_token')).toBe('t')
  })

  it('shows the error from the server', async () => {
    mockFetch({ 'POST /auth/login': { status: 401, body: { detail: 'Wrong email or password' } } })
    renderAt('/login', '/login', <Login />)
    await userEvent.type(screen.getByLabelText('Email'), 'p@x.com')
    await userEvent.type(screen.getByLabelText('Password'), 'nope')
    await userEvent.click(screen.getByRole('button', { name: 'Log in' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Wrong email or password')
  })
})

describe('Skill test', () => {
  it('answers, submits and shows a level placement', async () => {
    setToken('t')
    const questions = [1, 2].map((id) => ({ id, text: `Question ${id}?`, options: ['A', 'B', 'C', 'D'] }))
    const calls = mockFetch({
      'GET /auth/me': student,
      'POST /tests/python/start': { attempt_id: 9, track_slug: 'python', time_limit_minutes: 30,
        expires_at: new Date(Date.now() + 1800_000).toISOString(), questions },
      'POST /tests/attempts/9/submit': { score: 1, total: 2, percent: 50, level: 'intermediate', message: 'Your level placement: Intermediate. This is not a selection test.' },
    })
    renderAt('/test/python', '/test/:slug', <SkillTest />)
    expect(await screen.findByText('Question 1?')).toBeInTheDocument()
    expect(screen.getByText('Level placement, not a selection')).toBeInTheDocument()
    await userEvent.click(screen.getByLabelText('B'))
    await userEvent.click(screen.getByRole('button', { name: 'Next question' }))
    await userEvent.click(screen.getByRole('button', { name: 'See my level' }))
    expect(await screen.findByRole('heading', { name: 'Intermediate' })).toBeInTheDocument()
    expect(calls.find((c) => c.path === '/tests/attempts/9/submit')?.body).toEqual({ answers: [1, null] })
  })
})

describe('AI mentor chat', () => {
  it('shows answers with their sources and messages left', async () => {
    setToken('t')
    mockFetch({
      'GET /auth/me': student,
      'GET /enrollments/me': [{ id: 3, status: 'active', track_slug: 'python', track_title: 'Python Development', months: 3,
        price_inr: 499, total_weeks: 12, start_date: '2026-12-01', current_week: 1, mentor_name: null }],
      'POST /ai/chat': { answer: 'Use next(reader).', sources: ['Week 5 notes'], remaining_today: 29 },
    })
    renderAt('/mentor', '/mentor', <MentorChat />)
    const input = await screen.findByLabelText('Ask the AI mentor')
    await userEvent.type(input, 'How do I skip the header?')
    await userEvent.click(screen.getByRole('button', { name: 'Send' }))
    expect(await screen.findByText('Use next(reader).')).toBeInTheDocument()
    expect(screen.getByText('Week 5 notes')).toBeInTheDocument()
    expect(screen.getByText('29 messages left today')).toBeInTheDocument()
  })
})

describe('Mentor queue', () => {
  it('AI drafts feedback but the mentor sends the review', async () => {
    setToken('t')
    const calls = mockFetch({
      'GET /auth/me': { ...student, role: 'mentor' },
      'GET /mentor/queue': [{ submission_id: 5, enrollment_id: 3, student_name: 'Priya Deshmukh', track_title: 'Python',
        week_no: 1, task_title: 'Game', url: 'https://github.com/p/g', notes: '', attempt_no: 1, submitted_at: '2026-12-03T10:00:00Z' }],
      'POST /mentor/submissions/5/ai-draft': { draft: 'Draft feedback: nice README, add tests.' },
      'POST /mentor/submissions/5/review': { submission: {}, enrollment_status: 'active' },
    })
    renderAt('/mentor/queue', '/mentor/queue', <MentorQueue />)
    await userEvent.click(await screen.findByRole('button', { name: 'Draft feedback with AI' }))
    await waitFor(() => expect(screen.getByLabelText('Feedback for the student')).toHaveValue('Draft feedback: nice README, add tests.'))
    expect(calls.some((c) => c.path === '/mentor/submissions/5/review')).toBe(false)
    await userEvent.click(screen.getByRole('button', { name: 'Approve' }))
    await waitFor(() => expect(calls.find((c) => c.path === '/mentor/submissions/5/review')?.body)
      .toEqual({ score: 8, feedback: 'Draft feedback: nice README, add tests.', decision: 'approved' }))
  })
})

describe('Layout', () => {
  it('shows student tabs and the unread count', async () => {
    setToken('t')
    mockFetch({
      'GET /auth/me': student,
      'GET /notifications': { unread_count: 2, items: [] },
      'GET /notifications/stream': { status: 500, body: {} },
    })
    renderAt('/', '/', <Layout />)
    expect(await screen.findByRole('button', { name: 'Notifications, 2 unread' })).toBeInTheDocument()
    const tabs = screen.getAllByRole('navigation', { name: 'Main' })[1]
    expect(within(tabs).getByText('AI mentor')).toBeInTheDocument()
    expect(within(tabs).queryByText('Admin')).not.toBeInTheDocument()
  })

  it('shows public tabs when signed out', () => {
    mockFetch({})
    renderAt('/', '/', <Layout />)
    expect(screen.getAllByText('Verify').length).toBeGreaterThan(0)
    expect(screen.getByRole('link', { name: 'Log in' })).toBeInTheDocument()
  })
})

describe('AI mentor chat regression', () => {
  it('does not crash when scrollIntoView returns a Promise (newer Chrome)', async () => {
    setToken('t')
    const original = Element.prototype.scrollIntoView
    Element.prototype.scrollIntoView = (() => Promise.resolve()) as unknown as typeof original
    try {
      mockFetch({
        'GET /auth/me': student,
        'GET /enrollments/me': [{ id: 3, status: 'active', track_slug: 'python', track_title: 'Python Development', months: 3,
          price_inr: 499, total_weeks: 12, start_date: '2026-12-01', current_week: 1, mentor_name: null }],
        'POST /ai/chat': { answer: 'Use next(reader).', sources: [], remaining_today: 29 },
      })
      renderAt('/mentor', '/mentor', <MentorChat />)
      await userEvent.type(await screen.findByLabelText('Ask the AI mentor'), 'Hi there')
      await userEvent.click(screen.getByRole('button', { name: 'Send' }))
      expect(await screen.findByText('Use next(reader).')).toBeInTheDocument()
    } finally {
      Element.prototype.scrollIntoView = original
    }
  })
})
