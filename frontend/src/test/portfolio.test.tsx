import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { PortfolioSettings, PublicPortfolio } from '../pages/Portfolio'
import { mockFetch, renderAt } from './helpers'

afterEach(() => vi.unstubAllGlobals())

describe('Portfolio', () => {
  it('student turns it on with a handle', async () => {
    const calls = mockFetch({
      'GET /me/portfolio': { public: false, handle: null, headline: '', chat: false },
      'PUT /me/portfolio': { public: true, handle: 'priya-dev', headline: 'Python learner', chat: false },
    })
    renderAt('/portfolio', '/portfolio', <PortfolioSettings />)
    await userEvent.click(await screen.findByLabelText('Make my portfolio public'))
    await userEvent.type(screen.getByLabelText('Your link name'), 'Priya-Dev')
    await userEvent.type(screen.getByLabelText(/headline/), 'Python learner')
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))
    expect(await screen.findByRole('status')).toHaveTextContent('Your portfolio is public.')
    expect(calls.find((c) => c.method === 'PUT')!.body).toEqual({ public: true, handle: 'priya-dev', headline: 'Python learner', chat: false })
    expect(screen.getByRole('link', { name: 'Open my public page' })).toHaveAttribute('href', '/p/priya-dev')
  })

  it('shows a taken handle error', async () => {
    mockFetch({
      'GET /me/portfolio': { public: true, handle: 'x', headline: '', chat: false },
      'PUT /me/portfolio': { status: 409, body: { detail: 'That handle is taken' } },
    })
    renderAt('/portfolio', '/portfolio', <PortfolioSettings />)
    await userEvent.click(await screen.findByRole('button', { name: 'Save' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('That handle is taken')
  })

  it('public page lists approved projects and verifiable certificates', async () => {
    mockFetch({ 'GET /public/portfolio/priya-dev': {
      handle: 'priya-dev', name: 'Priya Deshmukh', headline: 'Python learner', note: 'Not a job or placement.',
      projects: [{ track: 'Python', week: 1, title: 'Number game', url: 'https://github.com/p/g', score: 9, reviewed_on: '2026-12-01', viva: 'code' }],
      certificates: [{ code: 'IF-PY-ABCDEFGH', track: 'Python', months: 3, issued_on: '2026-12-03' }], chat_enabled: false,
    } })
    renderAt('/p/priya-dev', '/p/:handle', <PublicPortfolio />)
    expect(await screen.findByRole('heading', { name: 'Priya Deshmukh' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Week 1: Number game' })).toHaveAttribute('rel', 'noopener noreferrer nofollow')
    expect(screen.getByText(/explained own code/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Verify IF-PY-ABCDEFGH/ })).toHaveAttribute('href', '/verify/IF-PY-ABCDEFGH')
    expect(screen.getByText('Not a job or placement.')).toBeInTheDocument()
  })

  it('visitors ask about verified work and see cited projects', async () => {
    const calls = mockFetch({
      'GET /public/portfolio/priya-dev': { handle: 'priya-dev', name: 'Priya', headline: '', note: 'n', projects: [], certificates: [], chat_enabled: true },
      'POST /public/portfolio/priya-dev/ask': { answer: 'Week 4 shows a REST client [P1].', note: 'AI answer based only on mentor-reviewed work.',
        sources: [{ id: 'P1', title: 'Week 4: Weather API client', url: 'https://github.com/p/w', commit: 'abcdef123' }] },
    })
    renderAt('/p/priya-dev', '/p/:handle', <PublicPortfolio />)
    await userEvent.type(await screen.findByLabelText('Your question'), 'Has she built an API?')
    await userEvent.click(screen.getByRole('button', { name: 'Ask' }))
    expect(await screen.findByText('Week 4 shows a REST client [P1].')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Week 4: Weather API client' })).toHaveAttribute('href', 'https://github.com/p/w')
    expect(screen.getByText('@abcdef1')).toBeInTheDocument()
    expect(calls.find((c) => c.method === 'POST')!.body).toEqual({ question: 'Has she built an API?' })
  })

  it('unknown or hidden portfolio', async () => {
    mockFetch({ 'GET /public/portfolio/nobody': { status: 404, body: { detail: 'No' } } })
    renderAt('/p/nobody', '/p/:handle', <PublicPortfolio />)
    expect(await screen.findByText('No public portfolio with this name.')).toBeInTheDocument()
  })
})
