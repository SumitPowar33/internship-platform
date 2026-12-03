import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AdaptivePanel } from '../pages/MentorStudents'
import { mockFetch, renderAt } from './helpers'

afterEach(() => vi.unstubAllGlobals())

describe('Adaptive tasks', () => {
  it('mentor drafts, edits and saves a tailored week', async () => {
    const skills = [
      { skill: 'Testing and debugging', score: 4.4, tasks: 1, evidence: [] },
      { skill: 'Files and data handling', score: 9, tasks: 1, evidence: [] },
      { skill: 'Security', score: null, tasks: 0, evidence: [] },
    ]
    const calls = mockFetch({
      'GET /mentor/students/4/skills': { skills, swaps: [], suggestion: { week_no: 3, task_id: 30, task_title: 'Weather API', skill: 'Testing and debugging', reason: 'Weakest so far (4.4/10).' } },
      'POST /mentor/students/4/adapt': { week_no: 3, task_id: 30, title: 'Weather API (focus: Testing)', brief: 'Add tests.', deliverables: 'Link', reason: 'More practice in testing', skill: 'Testing and debugging' },
      'PUT /mentor/students/4/swaps/3': { status: 200, body: {} },
    })
    renderAt('/x', '/x', <AdaptivePanel enrollmentId={4} />)
    expect(await screen.findByRole('img', { name: 'Testing and debugging: 4.4 out of 10 from 1 task' })).toBeInTheDocument()
    expect(screen.queryByText('Security')).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Draft a tailored version with AI' }))
    const title = await screen.findByLabelText('Title')
    await userEvent.clear(title)
    await userEvent.type(title, 'Weather API with tests')
    await userEvent.click(screen.getByRole('button', { name: 'Save for this student' }))
    const put = calls.find((c) => c.method === 'PUT')!
    expect(put.path).toBe('/mentor/students/4/swaps/3')
    expect(put.body).toMatchObject({ title: 'Weather API with tests', brief: 'Add tests.', skill: 'Testing and debugging' })
  })
})
