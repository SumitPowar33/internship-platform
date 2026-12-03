import { screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AchievementsPage } from '../pages/Achievements'
import { mockFetch, renderAt } from './helpers'

afterEach(() => vi.unstubAllGlobals())

const data = {
  xp: 730, level: 2, level_xp: 230, next_level_xp: 500, streak: 4, longest_streak: 9, active_today: false,
  last_7_days: [false, false, false, true, true, true, false],
  badges: [
    { key: 'first_approved', title: 'First project approved', how: 'Get one task approved', earned: true },
    { key: 'streak_30', title: '30-day streak', how: 'Study 30 days in a row', earned: false },
  ],
  recent: [{ at: '2026-12-02T10:00:00Z', xp: 180, label: 'Week 3 approved (8/10)' }],
}

describe('Badges and XP', () => {
  it('shows level, streak, days, badges and recent XP', async () => {
    mockFetch({ 'GET /me/achievements': data })
    renderAt('/achievements', '/achievements', <AchievementsPage />)
    expect(await screen.findByRole('heading', { name: '730 XP' })).toBeInTheDocument()
    expect(screen.getByText('4-day streak')).toBeInTheDocument()
    expect(screen.getByText('Study today to keep it')).toBeInTheDocument()
    expect(screen.getByRole('progressbar', { name: 'XP to next level' })).toHaveAttribute('aria-valuenow', '230')
    expect(within(screen.getByRole('list', { name: 'Last 7 days' })).getAllByText(/: studied/)).toHaveLength(3)
    expect(screen.getByText('1 of 2 badges · see all')).toBeInTheDocument()
    expect(screen.getByText('Study 30 days in a row')).toBeInTheDocument()
    expect(screen.getByText('+180')).toBeInTheDocument()
    expect(screen.getByText(/cannot be exchanged/)).toBeInTheDocument()
  })

  it('new students get a starting hint', async () => {
    mockFetch({ 'GET /me/achievements': { ...data, xp: 0, recent: [], badges: [] } })
    renderAt('/achievements', '/achievements', <AchievementsPage />)
    expect(await screen.findByText(/Submit your first task/)).toBeInTheDocument()
  })
})
