import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { SquadBoard } from '../pages/Squads'
import { mockFetch, renderAt } from './helpers'

afterEach(() => vi.unstubAllGlobals())

const REPO = 'https://github.com/team/app'
const base = {
  id: 1, name: 'Team Alpha', track_title: 'Python', repo_url: REPO, ends_on: null, members: 3, done: 0, total: 2, goal: 'Expense app',
  mentor_name: 'R. Kulkarni', can_manage: false,
  member_list: [
    { user_id: 1, name: 'Priya D.', is_me: true, tickets_done: 0, reviews_done: 0 },
    { user_id: 2, name: 'Rahul K.', is_me: false, tickets_done: 0, reviews_done: 1 },
  ],
  tickets: [
    { id: 10, title: 'Set up the repo', body: '', status: 'todo', assignee: null, assignee_id: null, reviewer: null, reviewer_id: null, pr_url: null, review_note: '' },
    { id: 11, title: 'CSV storage', body: '', status: 'review', assignee: 'Rahul K.', assignee_id: 2, reviewer: 'Priya D.', reviewer_id: 1, pr_url: `${REPO}/pull/4`, review_note: '' },
  ],
}

describe('Squad board', () => {
  it('member takes a ticket and reviews a teammate', async () => {
    const calls = mockFetch({
      'GET /squads/1': base,
      'PATCH /squads/1/tickets/10': { ...base, tickets: [{ ...base.tickets[0], status: 'doing', assignee: 'Priya D.', assignee_id: 1 }, base.tickets[1]] },
      'POST /squads/1/tickets/11/review': { ...base, tickets: [base.tickets[0], { ...base.tickets[1], status: 'doing', review_note: 'Add a test' }] },
    })
    renderAt('/squads/1', '/squads/:squadId', <SquadBoard />)
    expect(await screen.findByText('Rahul K. · 0 done · 1 reviews')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Pull request' })).toHaveAttribute('href', `${REPO}/pull/4`)
    await userEvent.click(screen.getByRole('button', { name: 'Take this ticket' }))
    expect(calls.find((c) => c.method === 'PATCH')!.body).toEqual({ take: true, status: 'doing' })
    const progress = await screen.findByRole('region', { name: 'In progress' })
    expect(within(progress).getByText('Set up the repo')).toBeInTheDocument()
    await userEvent.type(screen.getByLabelText('Review note'), 'Add a test')
    await userEvent.click(screen.getByRole('button', { name: 'Request changes' }))
    expect(calls.find((c) => c.path === '/squads/1/tickets/11/review')!.body).toEqual({ approve: false, note: 'Add a test' })
    expect(await screen.findByText('Review: Add a test')).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Plan tickets' })).not.toBeInTheDocument()
  })

  it('mentor drafts tickets with the AI and keeps only some', async () => {
    const calls = mockFetch({
      'GET /squads/1': { ...base, can_manage: true, member_list: base.member_list.map((m) => ({ ...m, is_me: false })) },
      'POST /squads/1/tickets/draft': [{ title: 'Set up the repo', body: '' }, { title: 'Build: totals', body: 'Done when…' }],
      'POST /squads/1/tickets': base,
    })
    renderAt('/squads/1', '/squads/:squadId', <SquadBoard />)
    await userEvent.click(await screen.findByRole('button', { name: /draft tickets/ }))
    await userEvent.click(await screen.findByLabelText('Set up the repo'))
    await userEvent.click(screen.getByRole('button', { name: 'Add selected tickets' }))
    expect(calls.find((c) => c.path === '/squads/1/tickets')!.body).toEqual([{ title: 'Build: totals', body: 'Done when…' }])
  })
})
