import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { MentorQueue } from '../pages/Staff'
import { VivaPage } from '../pages/Viva'
import { mockFetch, renderAt } from './helpers'

afterEach(() => vi.unstubAllGlobals())

const questions = [
  { path: 'game.py', start_line: 3, code: 'def play_round(secret, guess):', question: 'What does play_round return for a low guess?' },
  { path: 'scores.py', start_line: 3, code: 'def save_score(path, name, score):', question: 'Why does save_score use max()?' },
]
const open = {
  status: 'open', mode: 'code', note: '', repo: 'priya/game', commit_sha: 'a'.repeat(40), time_limit_minutes: 15,
  expires_at: new Date(Date.now() + 14 * 60_000).toISOString(), questions, answers: null, ai_use: null, ai_use_note: '',
}

describe('Explain your code (viva)', () => {
  it('starts, answers with an AI-use statement, and shows what was sent', async () => {
    const calls = mockFetch({
      'POST /submissions/7/viva/start': open,
      'POST /submissions/7/viva/answer': (_u: string, init?: RequestInit) => ({
        body: { ...open, status: 'answered', answers: JSON.parse(String(init?.body)).answers, ai_use: 'some' },
      }),
    })
    renderAt('/viva/7', '/viva/:submissionId', <VivaPage />)
    await userEvent.click(await screen.findByRole('button', { name: 'Start (15 minutes)' }))
    expect(await screen.findByText(/left$/)).toBeInTheDocument()
    expect(screen.getByText('Commit aaaaaaa')).toBeInTheDocument()
    await userEvent.type(screen.getByLabelText(questions[0].question), 'Too low')
    await userEvent.type(screen.getByLabelText(questions[1].question), 'Keeps the best score')
    await userEvent.click(screen.getByLabelText('AI helped with parts'))
    await userEvent.click(screen.getByRole('button', { name: 'Send answers' }))
    expect(await screen.findByRole('heading', { name: 'Answers sent' })).toBeInTheDocument()
    const sent = calls.find((c) => c.path === '/submissions/7/viva/answer')!
    expect(sent.body).toEqual({ answers: ['Too low', 'Keeps the best score'], ai_use: 'some', ai_use_note: '' })
    expect(screen.queryByText(/AI draft score/)).not.toBeInTheDocument()
  })

  it('project viva: no code shown, the reason is explained', async () => {
    mockFetch({ 'GET /submissions/9/viva': { ...open, mode: 'project', commit_sha: null, repo: null,
      note: 'Your link is not a GitHub repository, so these questions are about your project and how you built it.',
      questions: [{ path: '', start_line: 0, code: '', question: 'Which part of the dashboard was hardest?' }] } })
    const { container } = renderAt('/viva/9', '/viva/:submissionId', <VivaPage />)
    expect(await screen.findByLabelText('Which part of the dashboard was hardest?')).toBeInTheDocument()
    expect(screen.getByText(/not a GitHub repository/)).toBeInTheDocument()
    expect(container.querySelector('pre')).toBeNull()
    expect(screen.queryByText(/line 0/)).not.toBeInTheDocument()
  })

  it('blocks sending after the time is up', async () => {
    mockFetch({ 'GET /submissions/7/viva': { ...open, expires_at: new Date(Date.now() - 1000).toISOString() } })
    renderAt('/viva/7', '/viva/:submissionId', <VivaPage />)
    expect(await screen.findByText('Time is up')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Send answers' })).toBeDisabled()
  })

  it('explains when the link is not a GitHub repo, and offers a retry when GitHub fails', async () => {
    mockFetch({ 'GET /submissions/7/viva': { ...open, status: 'unsupported', note: 'Only public GitHub repos can be used.', questions: [] } })
    renderAt('/viva/7', '/viva/:submissionId', <VivaPage />)
    expect(await screen.findByText('Only public GitHub repos can be used.')).toBeInTheDocument()
    vi.unstubAllGlobals()

    mockFetch({ 'GET /submissions/8/viva': { ...open, status: 'failed', note: 'GitHub is busy.', questions: [] } })
    renderAt('/viva/8', '/viva/:submissionId', <VivaPage />)
    expect(await screen.findByText('GitHub is busy.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Try again' })).toBeEnabled()
  })

  it('shows start errors', async () => {
    mockFetch({ 'POST /submissions/7/viva/start': { status: 409, body: { detail: 'Already reviewed.' } } })
    renderAt('/viva/7', '/viva/:submissionId', <VivaPage />)
    await userEvent.click(await screen.findByRole('button', { name: 'Start (15 minutes)' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Already reviewed.')
  })

  it('mentor sees viva answers, AI use and the AI hint', async () => {
    const item = {
      submission_id: 7, enrollment_id: 1, student_name: 'Priya', track_title: 'Python', week_no: 1, task_title: 'Game',
      url: 'https://github.com/priya/game', notes: '', attempt_no: 1, submitted_at: '2026-12-01T10:00:00Z',
      viva_status: 'answered', viva_ai_score: 6, ai_use: 'some',
    }
    mockFetch({
      'GET /mentor/queue': [item],
      'GET /submissions/7/viva': { ...open, status: 'answered', answers: ['Too low', 'Best score'], ai_use: 'some',
        ai_use_note: 'json part', ai_score: 6, ai_feedback: 'Mostly specific.' },
    })
    renderAt('/mentor/queue', '/mentor/queue', <MentorQueue />)
    expect(await screen.findByText('AI hint 6/10')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Show viva answers' }))
    expect(await screen.findByText('Too low')).toBeInTheDocument()
    expect(screen.getByText(/AI draft score 6\/10/)).toHaveTextContent('you decide')
    expect(screen.getByText(/json part/)).toBeInTheDocument()
  })
})
