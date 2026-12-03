import { useState, type FormEvent } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { api, ApiError } from '../api'
import { homeFor, useAuth } from '../auth'

function ageFrom(dob: string): number | null {
  if (!dob) return null
  const d = new Date(dob)
  const now = new Date()
  let age = now.getFullYear() - d.getFullYear()
  if (now.getMonth() < d.getMonth() || (now.getMonth() === d.getMonth() && now.getDate() < d.getDate())) age--
  return age
}

export function Login() {
  const { login } = useAuth()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      const user = await login(email, password)
      const next = params.get('next')
      navigate(next && next.startsWith('/') && !next.startsWith('//') ? next : homeFor(user))
    } catch (err) {
      setError((err as ApiError).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="stack card" onSubmit={submit} style={{ maxWidth: 440, margin: '0 auto' }}>
      <h1>Log in</h1>
      {error && <p className="alert" role="alert">{error}</p>}
      <div className="field"><label htmlFor="email">Email</label>
        <input id="email" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></div>
      <div className="field"><label htmlFor="password">Password</label>
        <input id="password" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} /></div>
      <button className="btn primary block" disabled={busy}>{busy ? 'Signing in…' : 'Log in'}</button>
      <p className="small muted" style={{ margin: 0 }}>New here? <Link to={`/register${params.get('next') ? `?next=${params.get('next')}` : ''}`}>Create an account</Link></p>
    </form>
  )
}

export function Register() {
  const { login } = useAuth()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const [form, setForm] = useState({ name: '', email: '', password: '', dob: '', guardian_email: '', guardian_consent: false })
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const age = ageFrom(form.dob)
  const minor = age !== null && age < 18
  const set = (k: keyof typeof form, v: string | boolean) => setForm((f) => ({ ...f, [k]: v }))

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      const body: Record<string, unknown> = { name: form.name, email: form.email, password: form.password, dob: form.dob }
      if (minor) Object.assign(body, { guardian_email: form.guardian_email, guardian_consent: form.guardian_consent })
      await api('/auth/register', { body })
      const user = await login(form.email, form.password)
      const next = params.get('next')
      navigate(next && next.startsWith('/') && !next.startsWith('//') ? next : homeFor(user))
    } catch (err) {
      setError((err as ApiError).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="stack card" onSubmit={submit} style={{ maxWidth: 480, margin: '0 auto' }}>
      <h1>Create your account</h1>
      {error && <p className="alert" role="alert">{error}</p>}
      <div className="field"><label htmlFor="name">Full name</label>
        <input id="name" autoComplete="name" required minLength={2} value={form.name} onChange={(e) => set('name', e.target.value)} /></div>
      <div className="field"><label htmlFor="remail">Email</label>
        <input id="remail" type="email" autoComplete="email" required value={form.email} onChange={(e) => set('email', e.target.value)} /></div>
      <div className="field"><label htmlFor="rpassword">Password</label>
        <input id="rpassword" type="password" autoComplete="new-password" required minLength={8} aria-describedby="pw-help"
          value={form.password} onChange={(e) => set('password', e.target.value)} />
        <span id="pw-help" className="small muted">At least 8 characters, with a letter and a number.</span></div>
      <div className="field"><label htmlFor="dob">Date of birth</label>
        <input id="dob" type="date" required value={form.dob} onChange={(e) => set('dob', e.target.value)} /></div>
      {age !== null && age < 13 && <p className="alert">You need to be at least 13 to join.</p>}
      {minor && age >= 13 && (
        <fieldset className="card stack" style={{ background: 'var(--accent-soft)', borderColor: 'var(--accent-line)' }}>
          <legend className="small" style={{ fontWeight: 600 }}>Under 18: parent or guardian</legend>
          <div className="field"><label htmlFor="gemail">Parent or guardian email</label>
            <input id="gemail" type="email" required value={form.guardian_email} onChange={(e) => set('guardian_email', e.target.value)} /></div>
          <label className="check"><input type="checkbox" required checked={form.guardian_consent}
            onChange={(e) => set('guardian_consent', e.target.checked)} />My parent or guardian agrees to me joining InternForge.</label>
        </fieldset>
      )}
      <button className="btn primary block" disabled={busy || (age !== null && age < 13)}>{busy ? 'Creating…' : 'Create account'}</button>
      <p className="small muted" style={{ margin: 0 }}>We only ask for what we need. Already have an account? <Link to="/login">Log in</Link></p>
    </form>
  )
}
