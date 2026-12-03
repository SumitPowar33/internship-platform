import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { Account } from '../pages/Account'
import { mockFetch, renderAt } from './helpers'

afterEach(() => vi.unstubAllGlobals())

describe('Account', () => {
  it('deletes only after password and DELETE', async () => {
    const calls = mockFetch({ 'POST /me/delete': { status: 403, body: { detail: 'Wrong password' } } })
    renderAt('/account', '/account', <Account />)
    const btn = screen.getByRole('button', { name: 'Delete my account' })
    expect(btn).toBeDisabled()
    await userEvent.type(screen.getByLabelText('Your password'), 'nope')
    await userEvent.type(screen.getByLabelText('Type DELETE to confirm'), 'DELETE')
    await userEvent.click(btn)
    expect(await screen.findByRole('alert')).toHaveTextContent('Wrong password')
    expect(calls.find((c) => c.method === 'POST')!.body).toEqual({ password: 'nope', confirm: 'DELETE' })
  })

  it('offers a data download', () => {
    mockFetch({})
    renderAt('/account', '/account', <Account />)
    expect(screen.getByRole('button', { name: 'Download my data' })).toBeEnabled()
  })
})
