import { useMemo, useState, type FormEvent } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api, ApiError, type Enrollment, type Track } from '../api'
import { useAuth } from '../auth'
import { useApi } from '../useApi'

type Author = { name: string; role: string; is_me: boolean }
type QRow = {
  id: number; track_slug: string; week_no: number | null; title: string; author: Author; created_at: string
  votes: number; my_vote: boolean; answers: number; answered: boolean
}
type Answer = { id: number; body: string; author: Author; created_at: string; votes: number; my_vote: boolean; accepted: boolean }
type Question = QRow & { body: string; can_accept: boolean; answer_list: Answer[] }

const when = (iso: string) => new Date(iso).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })

function Who({ a }: { a: Author }) {
  return <span className="small muted">{a.name}{a.role !== 'student' ? ` · ${a.role === 'admin' ? 'Admin' : 'Mentor'}` : ''}</span>
}

/** Tracks the user can open: their started enrolments, or every track for staff. */
function useMyTracks() {
  const { user } = useAuth()
  const staff = user?.role === 'mentor' || user?.role === 'admin'
  const { data: enrollments } = useApi<Enrollment[]>(staff ? null : '/enrollments/me')
  const { data: tracks } = useApi<Track[]>(staff ? '/tracks' : null)
  return useMemo(() => staff
    ? (tracks ?? []).map((t) => ({ slug: t.slug, title: t.title }))
    : (enrollments ?? []).filter((e) => e.status === 'active' || e.status === 'completed').map((e) => ({ slug: e.track_slug, title: e.track_title })),
  [staff, tracks, enrollments])
}

function UpvoteButton({ kind, id, votes, mine, own, onChange }: {
  kind: 'question' | 'answer'; id: number; votes: number; mine: boolean; own: boolean; onChange: () => void
}) {
  const toggle = async () => {
    await api(`/forum/${kind}s/${id}/vote`, { method: mine ? 'DELETE' : 'PUT' })
    onChange()
  }
  return (
    <button type="button" className={mine ? 'btn dark' : 'btn'} style={{ minHeight: 40, padding: '0 12px' }}
      aria-pressed={mine} disabled={own} onClick={toggle} aria-label={`Upvote, ${votes} vote${votes === 1 ? '' : 's'}`}>
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" aria-hidden="true"><path d="M12 5l7 8h-4v6H9v-6H5z" /></svg>
      {votes}
    </button>
  )
}

export function Forum() {
  const tracks = useMyTracks()
  const [picked, setPicked] = useState('')
  const [sort, setSort] = useState<'new' | 'top' | 'unanswered'>('new')
  const [q, setQ] = useState('')
  const [asking, setAsking] = useState(false)
  const track = picked || tracks[0]?.slug || ''
  const params = new URLSearchParams({ track_slug: track, sort, ...(q && { q }) }).toString()
  const { data, error, reload } = useApi<QRow[]>(track ? `/forum/questions?${params}` : null)

  if (tracks.length === 0) return <p className="alert info">The doubt forum opens once your program has started.</p>
  return (
    <div className="stack">
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <h1>Doubt forum</h1>
        {tracks.length > 1 && (
          <select aria-label="Track" value={track} onChange={(e) => setPicked(e.target.value)} style={{ width: 'auto' }}>
            {tracks.map((t) => <option key={t.slug} value={t.slug}>{t.title}</option>)}
          </select>
        )}
      </div>
      {asking ? <AskForm track={track} onDone={() => { setAsking(false); reload() }} onCancel={() => setAsking(false)} />
        : <button className="btn primary" onClick={() => setAsking(true)}>Ask a question</button>}
      <label htmlFor="fsearch" className="sr-only">Search questions</label>
      <input id="fsearch" type="search" placeholder="Search questions…" value={q} onChange={(e) => setQ(e.target.value)} />
      <div className="row" role="group" aria-label="Sort">
        {(['new', 'top', 'unanswered'] as const).map((s) => (
          <button key={s} className={sort === s ? 'btn dark' : 'btn'} style={{ minHeight: 36, padding: '0 12px' }}
            aria-pressed={sort === s} onClick={() => setSort(s)}>{s === 'new' ? 'Newest' : s === 'top' ? 'Most upvoted' : 'Unanswered'}</button>
        ))}
      </div>
      {error && <p className="alert">{error.message}</p>}
      {data?.length === 0 && <p className="muted">No questions yet. Be the first to ask.</p>}
      {data?.map((r) => (
        <Link key={r.id} to={`/forum/${r.id}`} className="card stack" style={{ gap: 4, color: 'inherit' }}>
          <strong>{r.title}</strong>
          <span className="small muted">{r.week_no ? `Week ${r.week_no} · ` : ''}{r.author.name} · {when(r.created_at)} · {r.votes} upvote{r.votes === 1 ? '' : 's'} · {r.answers} answer{r.answers === 1 ? '' : 's'}</span>
          {r.answered && <span className="chip ok" style={{ alignSelf: 'flex-start' }}>Answered</span>}
        </Link>
      ))}
    </div>
  )
}

function AskForm({ track, onDone, onCancel }: { track: string; onDone: () => void; onCancel: () => void }) {
  const [title, setTitle] = useState('')
  const [body, setBody] = useState('')
  const [week, setWeek] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const send = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true); setError('')
    try {
      await api('/forum/questions', { body: { track_slug: track, title, body, week_no: week ? Number(week) : null } })
      onDone()
    } catch (err) {
      setError((err as ApiError).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <form className="card stack" onSubmit={send}>
      <label htmlFor="qtitle">Your question</label>
      <input id="qtitle" required minLength={10} maxLength={150} value={title} onChange={(e) => setTitle(e.target.value)} placeholder="How do I…?" />
      <label htmlFor="qbody">Details: what you tried and the error you see</label>
      <textarea id="qbody" required minLength={10} maxLength={4000} value={body} onChange={(e) => setBody(e.target.value)} />
      <label htmlFor="qweek">Week (optional)</label>
      <input id="qweek" type="number" min={1} max={52} value={week} onChange={(e) => setWeek(e.target.value)} style={{ width: 100 }} />
      <p className="small muted" style={{ margin: 0 }}>Don't paste passwords, API keys or personal details.</p>
      {error && <p className="alert" role="alert">{error}</p>}
      <div className="row"><button className="btn primary" disabled={busy}>Post question</button><button type="button" className="btn" onClick={onCancel}>Cancel</button></div>
    </form>
  )
}

export function ForumQuestion() {
  const { questionId = '' } = useParams()
  const { user } = useAuth()
  const staff = user?.role === 'mentor' || user?.role === 'admin'
  const { data: q, error, setData, reload } = useApi<Question>(`/forum/questions/${questionId}`)
  const [answer, setAnswer] = useState('')
  const [msg, setMsg] = useState('')
  if (error) return <p className="alert">{error.message}</p>
  if (!q) return <p className="muted">Loading…</p>

  const send = async (e: FormEvent) => {
    e.preventDefault()
    setMsg('')
    try {
      setData(await api<Question>(`/forum/questions/${q.id}/answers`, { body: { body: answer } }))
      setAnswer('')
    } catch (err) {
      setMsg((err as ApiError).message)
    }
  }
  const accept = async (id: number | null) => setData(await api<Question>(`/forum/questions/${q.id}/accept`, { body: { answer_id: id } }))
  const hide = async (kind: 'question' | 'answer', id: number) => { await api(`/forum/${kind}s/${id}/hide`, { method: 'POST' }); reload() }

  return (
    <div className="stack">
      <Link to="/forum" className="small">All questions</Link>
      <article className="card stack" style={{ gap: 8 }}>
        <h1 style={{ fontSize: 21 }}>{q.title}</h1>
        <Who a={q.author} />
        <p style={{ margin: 0, whiteSpace: 'pre-wrap' }}>{q.body}</p>
        <div className="row">
          <UpvoteButton kind="question" id={q.id} votes={q.votes} mine={q.my_vote} own={q.author.is_me} onChange={reload} />
          {staff && <button className="btn" style={{ minHeight: 40 }} onClick={() => hide('question', q.id)}>Hide question</button>}
        </div>
      </article>
      <h2 style={{ fontSize: 17 }}>{q.answer_list.length} answer{q.answer_list.length === 1 ? '' : 's'}</h2>
      {q.answer_list.map((a) => (
        <article key={a.id} className="card stack" style={{ gap: 6, borderColor: a.accepted ? 'var(--ok)' : undefined }}>
          {a.accepted && <span className="chip ok" style={{ alignSelf: 'flex-start' }}>Accepted answer</span>}
          <Who a={a.author} />
          <p style={{ margin: 0, whiteSpace: 'pre-wrap' }}>{a.body}</p>
          <div className="row">
            <UpvoteButton kind="answer" id={a.id} votes={a.votes} mine={a.my_vote} own={a.author.is_me} onChange={reload} />
            {q.can_accept && (a.accepted
              ? <button className="btn" style={{ minHeight: 40 }} onClick={() => accept(null)}>Unmark</button>
              : <button className="btn" style={{ minHeight: 40 }} onClick={() => accept(a.id)}>Mark as answer</button>)}
            {staff && <button className="btn" style={{ minHeight: 40 }} onClick={() => hide('answer', a.id)}>Hide</button>}
          </div>
        </article>
      ))}
      <form className="stack" onSubmit={send}>
        <label htmlFor="answer">Your answer</label>
        <textarea id="answer" required minLength={5} maxLength={4000} value={answer} onChange={(e) => setAnswer(e.target.value)} />
        {msg && <p className="alert" role="alert">{msg}</p>}
        <button className="btn primary">Post answer</button>
      </form>
    </div>
  )
}

type LiveClass = {
  id: number; track_slug: string; track_title: string; title: string; description: string; starts_at: string; ends_at: string
  minutes: number; host_name: string | null; state: 'upcoming' | 'open' | 'ended' | 'cancelled'; join_url: string | null
}

const fmt = (iso: string) => new Date(iso).toLocaleString('en-IN', { weekday: 'short', day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })

export function LiveClasses() {
  const { user } = useAuth()
  const staff = user?.role === 'mentor' || user?.role === 'admin'
  const { data, error, reload } = useApi<LiveClass[]>('/live-classes')
  const cancel = async (id: number) => { await api(`/live-classes/${id}/cancel`, { method: 'POST' }); reload() }
  return (
    <div className="stack">
      <h1>Live classes</h1>
      <p className="muted small" style={{ margin: 0 }}>The join button appears 10 minutes before the class starts.</p>
      {staff && <ScheduleForm onDone={reload} />}
      {error && <p className="alert">{error.message}</p>}
      {data?.length === 0 && <p className="muted">No classes scheduled yet.</p>}
      {data?.map((c) => (
        <section key={c.id} className="card stack" style={{ gap: 6, opacity: c.state === 'ended' || c.state === 'cancelled' ? 0.65 : 1 }}>
          <div className="row" style={{ justifyContent: 'space-between' }}>
            <strong>{c.title}</strong>
            {c.state === 'open' && <span className="chip ok">Live now</span>}
            {c.state === 'cancelled' && <span className="chip warn">Cancelled</span>}
            {c.state === 'ended' && <span className="chip gray">Ended</span>}
          </div>
          <span className="small muted">{fmt(c.starts_at)} · {c.minutes} min · {c.track_title}{c.host_name ? ` · ${c.host_name}` : ''}</span>
          {c.description && <p className="small" style={{ margin: 0 }}>{c.description}</p>}
          {c.join_url && c.state !== 'cancelled' && (
            <a className={c.state === 'open' ? 'btn primary' : 'btn'} href={c.join_url} target="_blank" rel="noopener noreferrer">
              {c.state === 'open' ? 'Join class' : 'Open link (host)'}</a>
          )}
          {staff && c.state === 'upcoming' && <button className="btn" onClick={() => cancel(c.id)}>Cancel class</button>}
        </section>
      ))}
    </div>
  )
}

function ScheduleForm({ onDone }: { onDone: () => void }) {
  const tracks = useMyTracks()
  const [open, setOpen] = useState(false)
  const [f, setF] = useState({ track_slug: '', title: '', description: '', date: '', time: '18:00', minutes: '60', join_url: '' })
  const [error, setError] = useState('')
  if (!open) return <button className="btn" onClick={() => setOpen(true)}>Schedule a class</button>
  const send = async (e: FormEvent) => {
    e.preventDefault()
    setError('')
    try {
      await api('/live-classes', { body: {
        track_slug: f.track_slug || tracks[0]?.slug, title: f.title, description: f.description, minutes: Number(f.minutes),
        join_url: f.join_url, starts_at: `${f.date}T${f.time}:00+05:30`,
      } })
      setOpen(false)
      onDone()
    } catch (err) {
      setError((err as ApiError).message)
    }
  }
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value })
  return (
    <form className="card stack" onSubmit={send}>
      <label htmlFor="ltrack">Track</label>
      <select id="ltrack" value={f.track_slug || tracks[0]?.slug || ''} onChange={set('track_slug')}>
        {tracks.map((t) => <option key={t.slug} value={t.slug}>{t.title}</option>)}
      </select>
      <label htmlFor="ltitle">Title</label>
      <input id="ltitle" required minLength={3} maxLength={150} value={f.title} onChange={set('title')} />
      <label htmlFor="ldesc">What you will cover (optional)</label>
      <input id="ldesc" maxLength={1000} value={f.description} onChange={set('description')} />
      <div className="row">
        <div className="stack" style={{ gap: 4 }}><label htmlFor="ldate">Date</label><input id="ldate" type="date" required value={f.date} onChange={set('date')} /></div>
        <div className="stack" style={{ gap: 4 }}><label htmlFor="ltime">Time (IST)</label><input id="ltime" type="time" required value={f.time} onChange={set('time')} /></div>
        <div className="stack" style={{ gap: 4 }}><label htmlFor="lmin">Minutes</label><input id="lmin" type="number" min={15} max={240} value={f.minutes} onChange={set('minutes')} style={{ width: 90 }} /></div>
      </div>
      <label htmlFor="lurl">Meeting link (Google Meet, Zoom, Jitsi, Teams or Webex)</label>
      <input id="lurl" type="url" required value={f.join_url} onChange={set('join_url')} placeholder="https://meet.google.com/…" />
      {error && <p className="alert" role="alert">{error}</p>}
      <div className="row"><button className="btn primary">Schedule and notify students</button><button type="button" className="btn" onClick={() => setOpen(false)}>Cancel</button></div>
    </form>
  )
}
