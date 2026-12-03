import { useEffect, useState, type FormEvent } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api, ApiError } from '../api'
import { useApi } from '../useApi'

type Settings = { public: boolean; handle: string | null; headline: string }
type Portfolio = {
  handle: string; name: string; headline: string; note: string
  projects: { track: string; week: number; title: string; url: string; score: number | null; reviewed_on: string | null; viva: string | null }[]
  certificates: { code: string; track: string; months: number; issued_on: string }[]
}

/** Student: turn the public portfolio on or off. */
export function PortfolioSettings() {
  const { data } = useApi<Settings>('/me/portfolio')
  const [form, setForm] = useState<Settings | null>(null)
  const [msg, setMsg] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => { if (data) setForm({ ...data, handle: data.handle ?? '' }) }, [data])
  if (!form) return <p className="muted">Loading…</p>

  const save = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true); setError(''); setMsg('')
    try {
      const saved = await api<Settings>('/me/portfolio', { method: 'PUT', body: { ...form, handle: form.handle || null } })
      setForm({ ...saved, handle: saved.handle ?? '' })
      setMsg(saved.public ? 'Your portfolio is public.' : 'Your portfolio is hidden.')
    } catch (err) {
      setError((err as ApiError).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="stack" onSubmit={save}>
      <h1>Public portfolio</h1>
      <p className="muted small" style={{ margin: 0 }}>A page for recruiters with your approved projects, mentor scores and certificates.
        It never shows your email, date of birth, guardian details, mentor comments or AI chats.</p>
      <label className="row" style={{ gap: 10 }}>
        <input type="checkbox" checked={form.public} onChange={(e) => setForm({ ...form, public: e.target.checked })} />
        Make my portfolio public
      </label>
      <label htmlFor="handle">Your link name</label>
      <div className="row" style={{ gap: 6 }}><span className="muted small">/p/</span>
        <input id="handle" value={form.handle ?? ''} maxLength={30} autoCapitalize="none" placeholder="priya-dev"
          onChange={(e) => setForm({ ...form, handle: e.target.value.toLowerCase() })} style={{ flex: 1 }} /></div>
      <label htmlFor="headline">One-line headline (optional)</label>
      <input id="headline" value={form.headline} maxLength={140} placeholder="Python learner building data tools"
        onChange={(e) => setForm({ ...form, headline: e.target.value })} />
      {error && <p className="alert" role="alert">{error}</p>}
      {msg && <p className="alert ok" role="status">{msg}</p>}
      <button className="btn primary" disabled={busy}>{busy ? 'Saving…' : 'Save'}</button>
      {form.public && form.handle && <Link to={`/p/${form.handle}`}>Open my public page</Link>}
    </form>
  )
}

/** Public: anyone with the link. */
export function PublicPortfolio() {
  const { handle = '' } = useParams()
  const { data, error } = useApi<Portfolio>(`/public/portfolio/${encodeURIComponent(handle)}`)
  if (error) return <p className="alert">No public portfolio with this name.</p>
  if (!data) return <p className="muted">Loading…</p>
  const tracks = [...new Set(data.projects.map((p) => p.track))]
  return (
    <div className="stack">
      <div><h1 style={{ marginBottom: 4 }}>{data.name}</h1>{data.headline && <p className="muted" style={{ margin: 0 }}>{data.headline}</p>}</div>
      {data.certificates.length > 0 && (
        <section className="stack" style={{ gap: 8 }}>
          <h2 style={{ fontSize: 17 }}>Certificates</h2>
          {data.certificates.map((c) => (
            <Link key={c.code} to={`/verify/${c.code}`} className="card row" style={{ justifyContent: 'space-between' }}>
              <span>{c.track} · {c.months} months</span><span className="small muted">Verify {c.code}</span>
            </Link>
          ))}
        </section>
      )}
      {tracks.map((t) => (
        <section key={t} className="stack" style={{ gap: 8 }}>
          <h2 style={{ fontSize: 17 }}>{t} projects</h2>
          {data.projects.filter((p) => p.track === t).map((p) => (
            <div key={`${p.track}-${p.week}`} className="card stack" style={{ gap: 4 }}>
              <div className="row" style={{ justifyContent: 'space-between' }}>
                <a href={p.url} target="_blank" rel="noopener noreferrer nofollow"><strong>Week {p.week}: {p.title}</strong></a>
                {p.score != null && <span className="chip ok">{p.score}/10</span>}
              </div>
              <span className="small muted">Mentor-approved{p.reviewed_on ? ` on ${p.reviewed_on}` : ''}{p.viva === 'code' ? ' · explained own code in a viva' : p.viva === 'project' ? ' · project viva answered' : ''}</span>
            </div>
          ))}
        </section>
      ))}
      {data.projects.length === 0 && <p className="muted">No approved projects yet.</p>}
      <p className="muted small">{data.note}</p>
    </div>
  )
}
