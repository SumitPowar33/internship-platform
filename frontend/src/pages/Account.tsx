import { useState, type FormEvent } from 'react'
import { api, ApiError, getToken } from '../api'
import { useAuth } from '../auth'

export function Account() {
  const { user, logout } = useAuth()
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const download = async () => {
    setError('')
    const r = await fetch('/api/me/export', { headers: { Authorization: `Bearer ${getToken()}` } })
    if (!r.ok) { setError('Could not prepare your data. Try again.'); return }
    const url = URL.createObjectURL(await r.blob())
    const a = document.createElement('a')
    a.href = url
    a.download = 'internforge-my-data.json'
    a.click()
    URL.revokeObjectURL(url)
  }

  const remove = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true); setError('')
    try {
      await api('/me/delete', { body: { password, confirm } })
      logout()
    } catch (err) {
      setError((err as ApiError).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="stack">
      <h1>Your account</h1>
      <p className="muted" style={{ margin: 0 }}>{user?.name} · {user?.email}</p>
      <section className="card stack" style={{ gap: 8 }}>
        <h2 style={{ fontSize: 17 }}>Download your data</h2>
        <p className="small muted" style={{ margin: 0 }}>A file with your profile, programs, submissions, mentor feedback, vivas, AI mentor chats, quiz results, forum posts and notifications.</p>
        <button className="btn" onClick={download}>Download my data</button>
      </section>
      <form className="card stack" style={{ gap: 8, borderColor: 'var(--danger)' }} onSubmit={remove}>
        <h2 style={{ fontSize: 17 }}>Delete your account</h2>
        <p className="small" style={{ margin: 0 }}>This removes your account, programs, submissions, certificates, chats and posts for good. Certificate links you shared will stop working. Download your data first if you want a copy.</p>
        <label htmlFor="delpw">Your password</label>
        <input id="delpw" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
        <label htmlFor="delconfirm">Type DELETE to confirm</label>
        <input id="delconfirm" required value={confirm} onChange={(e) => setConfirm(e.target.value)} autoCapitalize="characters" />
        {error && <p className="alert" role="alert">{error}</p>}
        <button className="btn" style={{ color: 'var(--danger)', borderColor: 'var(--danger)' }} disabled={busy || confirm !== 'DELETE'}>
          {busy ? 'Deleting…' : 'Delete my account'}</button>
      </form>
    </div>
  )
}
