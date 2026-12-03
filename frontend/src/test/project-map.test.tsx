import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ProjectMapPage } from '../pages/ProjectMap'
import { mockFetch, renderAt } from './helpers'

afterEach(() => vi.unstubAllGlobals())

const map = {
  submission_id: 7, task_title: 'Expense app', repo: 'priya/app', commit_sha: 'c'.repeat(40), files: 42, stack: ['Python', 'React'],
  layers: [
    { key: 'ui', title: 'Pages and UI', what: 'What the user sees', count: 9, files: ['src/App.tsx'] },
    { key: 'api', title: 'API and routes', what: 'Receives requests', count: 2, files: ['app/main.py', 'app/routes.py'] },
    { key: 'data', title: 'Data and models', what: 'Tables', count: 1, files: ['app/models.py'] },
  ],
  links: [{ from: 'ui', to: 'api' }, { from: 'api', to: 'data' }], built_at: '2026-12-03T10:00:00Z',
}

describe('Your project in 3D', () => {
  it('builds the map the first time and lets you explore layers', async () => {
    const calls = mockFetch({ 'GET /submissions/7/architecture': { status: 404, body: { detail: 'No map yet' } }, 'POST /submissions/7/architecture': map })
    renderAt('/project-map/7', '/project-map/:submissionId', <ProjectMapPage />)
    expect(await screen.findByText(/priya\/app @ccccccc · 42 files · Python, React/)).toBeInTheDocument()
    expect(calls.some((c) => c.method === 'POST')).toBe(true)
    expect(screen.getByRole('tabpanel', { name: 'Pages and UI' })).toHaveTextContent('and 8 more')
    await userEvent.click(screen.getByRole('tab', { name: /API and routes/ }))
    const panel = screen.getByRole('tabpanel', { name: 'API and routes' })
    expect(panel).toHaveTextContent('app/routes.py')
    expect(panel).toHaveTextContent('Talks to: Pages and UI, Data and models')
    await userEvent.click(screen.getByRole('button', { name: 'Flat view' }))
    expect(screen.getByRole('button', { name: 'Turn left' })).toBeDisabled()
  })

  it('explains when the repo cannot be read', async () => {
    mockFetch({ 'GET /submissions/7/architecture': { status: 404, body: { detail: 'x' } },
      'POST /submissions/7/architecture': { status: 409, body: { detail: 'We could not find this repository. Is it public?' } } })
    renderAt('/project-map/7', '/project-map/:submissionId', <ProjectMapPage />)
    expect(await screen.findByText(/Is it public\?/)).toBeInTheDocument()
  })
})
