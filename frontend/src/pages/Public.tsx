import { useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api, ApiError, inr, type Track, type TrackDetail } from '../api'
import { useAuth } from '../auth'
import { useApi } from '../useApi'

export function Home() {
  const { data: tracks } = useApi<Track[]>('/tracks')
  return (
    <div className="stack">
      <section className="hero">
        <span className="chip dark" style={{ alignSelf: 'flex-start' }}>Online Project Training Program</span>
        <h1 style={{ fontSize: 30 }}>Build real projects. Get real mentor feedback.</h1>
        <p>Weekly tasks reviewed by mentors, an AI mentor for questions, and a certificate anyone can verify.</p>
        <Link to="/tracks" className="btn primary block">Take the free skill test</Link>
        <span className="small" style={{ color: '#9ca3af', textAlign: 'center' }}>10 questions · 30 minutes · free</span>
      </section>
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <h2 style={{ fontSize: 19 }}>Choose your track</h2>
        <Link to="/tracks">All tracks →</Link>
      </div>
      <div className="grid2">
        {(tracks ?? []).slice(0, 4).map((t) => (
          <Link key={t.slug} to={`/tracks/${t.slug}`} className="card" style={{ color: 'inherit', textDecoration: 'none', padding: 12 }}>
            <strong>{t.title}</strong>
          </Link>
        ))}
      </div>
      <h2 style={{ fontSize: 19 }}>Programs</h2>
      <div className="grid2">
        <div className="card"><span className="muted small">3 months</span><h3 style={{ fontSize: 24 }}>{inr(499)}</h3><span className="muted small">12 weekly tasks</span></div>
        <div className="card" style={{ background: 'var(--accent-soft)', border: '2px solid var(--accent)' }}>
          <span className="small" style={{ color: 'var(--warn)', fontWeight: 600 }}>6 months</span>
          <h3 style={{ fontSize: 24 }}>{inr(999)}</h3><span className="muted small">24 weekly tasks</span>
        </div>
      </div>
      <p className="small muted">A training program with real projects. Not a job offer or a placement guarantee.</p>
    </div>
  )
}

export function Tracks() {
  const { data, error, loading } = useApi<Track[]>('/tracks')
  return (
    <div className="stack">
      <h1>Tracks</h1>
      {loading && <p className="muted">Loading…</p>}
      {error && <p className="alert">{error.message}</p>}
      <div className="stack">
        {(data ?? []).map((t) => (
          <Link key={t.slug} to={`/tracks/${t.slug}`} className="card" style={{ color: 'inherit', textDecoration: 'none' }}>
            <h2 style={{ fontSize: 18 }}>{t.title}</h2>
            <p className="muted small" style={{ margin: '4px 0 8px' }}>{t.summary}</p>
            <div className="row">{t.programs.map((p) => <span key={p.id} className="chip">{p.months} months · {inr(p.price_inr)}</span>)}</div>
          </Link>
        ))}
      </div>
    </div>
  )
}

export function TrackPage() {
  const { slug = '' } = useParams()
  const { user } = useAuth()
  const navigate = useNavigate()
  const { data: track, error } = useApi<TrackDetail>(`/tracks/${slug}`)
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)

  const enroll = async (programId: number) => {
    if (!user) return navigate(`/register?next=/tracks/${slug}`)
    try {
      const res = await api<{ payment: { message: string } }>('/enrollments', { body: { program_id: programId } })
      setMsg({ ok: true, text: res.payment.message })
    } catch (e) {
      setMsg({ ok: false, text: (e as ApiError).message })
    }
  }

  if (error) return <p className="alert">{error.message}</p>
  if (!track) return <p className="muted">Loading…</p>
  return (
    <div className="stack">
      <h1>{track.title}</h1>
      <p className="muted" style={{ margin: 0 }}>{track.summary}</p>
      <div className="card stack">
        <strong>Start with the free skill test</strong>
        <span className="small muted">It places you at a level so we can suggest where to start. Everyone can join.</span>
        <Link to={user ? `/test/${track.slug}` : `/register?next=/test/${track.slug}`} className="btn primary">Take the free skill test</Link>
      </div>
      {msg && <p className={msg.ok ? 'alert ok' : 'alert'} role="status">{msg.text}</p>}
      <div className="grid2">
        {track.programs.map((p) => (
          <div key={p.id} className="card stack" style={{ gap: 6 }}>
            <span className="muted small">{p.months} months · {p.total_weeks} weekly tasks</span>
            <h3 style={{ fontSize: 24 }}>{inr(p.price_inr)}</h3>
            <button className="btn dark" onClick={() => enroll(p.id)} disabled={user !== null && user.role !== 'student'}>Join</button>
          </div>
        ))}
      </div>
      <h2 style={{ fontSize: 18 }}>What you will build</h2>
      <ol className="card" style={{ margin: 0, paddingLeft: 36 }}>
        {track.curriculum.map((w) => <li key={w.week_no} style={{ padding: '4px 0' }}>{w.title}</li>)}
      </ol>
    </div>
  )
}

type VerifyOut = {
  valid: boolean; code: string; student_name: string; track_title: string; months: number
  program: string; issued_on: string; status: string; note: string
  evidence?: { weeks: EvidenceWeek[] } | null; evidence_sha256?: string | null; signing_key_id?: string | null
  signature_valid?: boolean | null
}
type EvidenceWeek = {
  week: number; task: string; url: string; commit: string | null; mentor_score: number | null
  reviewed_on: string | null; first_attempt: boolean; viva: string | null; ai_use: string | null
}
const AI_USE_SHORT: Record<string, string> = { none: 'Own work', some: 'AI helped', most: 'Mostly AI' }

function Evidence({ data }: { data: VerifyOut }) {
  if (!data.evidence) return null
  const weeks = data.evidence.weeks
  return (
    <div className="stack" style={{ gap: 8 }}>
      <h3 style={{ fontSize: 17, margin: 0 }}>Work behind this certificate</h3>
      {data.signature_valid
        ? <p className="alert ok small" style={{ margin: 0 }}>Signature checked: this record has not been changed since it was issued.</p>
        : <p className="alert small" style={{ margin: 0 }}>Signature does not match. This record may have been changed; contact us.</p>}
      <div style={{ overflowX: 'auto' }}>
        <table className="small" style={{ width: '100%', borderCollapse: 'collapse' }}>
          <thead><tr><th align="left">Week</th><th align="left">Project</th><th align="left">Mentor score</th><th align="left">Viva</th><th align="left">AI use</th></tr></thead>
          <tbody>
            {weeks.map((w) => (
              <tr key={w.week}>
                <td>{w.week}</td>
                <td><a href={w.url} target="_blank" rel="noopener noreferrer nofollow">{w.task}</a>
                  {w.commit && <span className="muted"> @{w.commit.slice(0, 7)}</span>}</td>
                <td>{w.mentor_score ?? '–'}/10{w.first_attempt ? '' : ' (resubmitted)'}</td>
                <td>{w.viva === 'code' ? 'Code' : w.viva === 'project' ? 'Project' : '–'}</td>
                <td>{w.ai_use ? AI_USE_SHORT[w.ai_use] : '–'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted small" style={{ margin: 0 }}>Ed25519 key {data.signing_key_id} · SHA-256 {data.evidence_sha256?.slice(0, 16)}…
        {' '}Check it yourself with the public key at <code>/api/public/evidence-key</code>.</p>
    </div>
  )
}

export function Verify() {
  const { code: initial = '' } = useParams()
  const navigate = useNavigate()
  const [code, setCode] = useState(initial)
  const { data, error, loading } = useApi<VerifyOut>(initial ? `/public/verify/${encodeURIComponent(initial)}` : null)

  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (code.trim()) navigate(`/verify/${encodeURIComponent(code.trim().toUpperCase())}`)
  }

  return (
    <div className="stack">
      <h1>Verify a certificate</h1>
      <form onSubmit={submit} className="row" style={{ alignItems: 'flex-end' }}>
        <div className="field" style={{ flex: 1, minWidth: 220 }}>
          <label htmlFor="code">Certificate ID</label>
          <input id="code" value={code} onChange={(e) => setCode(e.target.value)} placeholder="IF-PY-XXXXXXXX" autoComplete="off" />
        </div>
        <button className="btn dark" type="submit">Check</button>
      </form>
      {loading && <p className="muted">Checking…</p>}
      {error && <p className="alert" role="status">{error.status === 404 ? 'No certificate has this ID.' : error.message}</p>}
      {data && (
        <div className="card stack" role="status">
          <span className={data.valid ? 'chip ok' : 'chip warn'} style={{ alignSelf: 'flex-start' }}>
            {data.valid ? 'Valid certificate' : 'Revoked certificate'}
          </span>
          <h2 style={{ fontSize: 24 }}>{data.student_name}</h2>
          <p style={{ margin: 0 }}>{data.track_title} · {data.program} ({data.months} months)</p>
          <p className="muted small" style={{ margin: 0 }}>ID {data.code} · issued {new Date(data.issued_on).toLocaleDateString('en-IN', { dateStyle: 'medium' })}</p>
          <p className="muted small" style={{ margin: 0 }}>{data.note}</p>
          <Evidence data={data} />
        </div>
      )}
    </div>
  )
}
