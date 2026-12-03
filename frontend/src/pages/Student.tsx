import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api, ApiError, getToken, type Certificate, type Enrollment, type Resource, type TaskItem } from '../api'
import { useAuth } from '../auth'
import { Icon } from '../components/Icon'
import { useApi } from '../useApi'
import { AchievementsCard } from './Achievements'
import { Stars, useMyRatings } from '../components/Stars'
import { PushToggle } from '../components/PushToggle'

const STATUS: Record<string, { label: string; cls: string }> = {
  pending: { label: 'Waiting for review', cls: 'chip gray' },
  approved: { label: 'Approved', cls: 'chip ok' },
  changes_requested: { label: 'Changes requested', cls: 'chip warn' },
}

export function Dashboard() {
  const { user } = useAuth()
  const { data: enrollments, loading } = useApi<Enrollment[]>('/enrollments/me')
  const active = enrollments?.find((e) => e.status === 'active' || e.status === 'completed')
  const pending = enrollments?.filter((e) => e.status === 'pending_payment') ?? []
  const { data: tasks } = useApi<TaskItem[]>(active ? `/enrollments/${active.id}/tasks` : null)
  const approved = tasks?.filter((t) => t.latest_submission?.status === 'approved').length ?? 0
  const thisWeek = tasks?.filter((t) => t.unlocked).at(-1)
  const recent = (tasks ?? []).filter((t) => t.latest_submission).slice(-3).reverse()

  return (
    <div className="stack">
      <div><span className="muted small">Welcome back</span><h1 style={{ fontSize: 22 }}>{user?.name}</h1></div>
      {loading && <p className="muted">Loading…</p>}
      {pending.map((e) => (
        <p key={e.id} className="alert info">Your {e.track_title} seat is reserved. We will start your program once payment is confirmed.</p>
      ))}
      {!loading && !active && pending.length === 0 && (
        <div className="card stack">
          <strong>You have not joined a program yet</strong>
          <Link to="/tracks" className="btn primary">Choose a track</Link>
        </div>
      )}
      {active && (
        <>
          <section className="card dark stack" style={{ gap: 10 }}>
            <div className="row" style={{ justifyContent: 'space-between' }}>
              <div><span className="small muted">{active.track_title} · {active.months} months</span>
                <h2 style={{ fontSize: 20 }}>{active.status === 'completed' ? 'Program completed' : `Week ${active.current_week} of ${active.total_weeks}`}</h2></div>
            </div>
            <div className="progress" aria-hidden="true"><span style={{ width: `${(approved / active.total_weeks) * 100}%` }} /></div>
            <span className="small muted">{approved} of {active.total_weeks} tasks approved{active.mentor_name ? ` · Mentor: ${active.mentor_name}` : ''}</span>
          </section>
          <AchievementsCard />
          <nav className="row" aria-label="Community" style={{ gap: 8 }}>
            <Link to="/forum" className="btn" style={{ flex: 1 }}>Doubt forum</Link>
            <Link to="/live" className="btn" style={{ flex: 1 }}>Live classes</Link>
            <Link to="/squads" className="btn" style={{ flex: 1 }}>Squad</Link>
          </nav>
          <PushToggle />
          {active.status === 'completed' ? (
            <Link to="/certificates" className="btn primary">Get your certificate</Link>
          ) : thisWeek && (
            <section className="card stack" style={{ gap: 8 }}>
              <span className="eyebrow">This week's task</span>
              <h2 style={{ fontSize: 18 }}>{thisWeek.title}</h2>
              <p className="muted small" style={{ margin: 0 }}>{thisWeek.brief}</p>
              <Link to={`/learn/${active.id}#week-${thisWeek.week_no}`} className="btn primary">Open task and submit</Link>
            </section>
          )}
          {recent.length > 0 && (
            <section className="stack" style={{ gap: 8 }}>
              <h2 style={{ fontSize: 17 }}>Recent submissions</h2>
              {recent.map((t) => {
                const s = STATUS[t.latest_submission!.status]
                return (
                  <div key={t.id} className="card row" style={{ padding: 12 }}>
                    <div style={{ flex: 1 }}><strong className="small">Week {t.week_no} · {t.title}</strong>
                      {t.latest_submission!.score !== null && <div className="small muted">Score {t.latest_submission!.score}/10</div>}</div>
                    <span className={s.cls}>{s.label}</span>
                  </div>
                )
              })}
            </section>
          )}
          <Link to="/mentor" className="card row" style={{ color: 'inherit', textDecoration: 'none', background: 'var(--accent-soft)', borderColor: 'var(--accent-line)' }}>
            <Icon name="chat" />
            <span style={{ flex: 1 }}><strong className="small">Stuck? Ask the AI mentor</strong><br /><span className="small muted">Answers from your course notes</span></span>
          </Link>
        </>
      )}
    </div>
  )
}

function SubmitForm({ task, onDone }: { task: TaskItem; onDone: () => void }) {
  const [url, setUrl] = useState('')
  const [notes, setNotes] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      await api(`/tasks/${task.id}/submissions`, { body: { url, notes } })
      onDone()
    } catch (err) {
      setError((err as ApiError).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <form className="stack" onSubmit={submit}>
      {error && <p className="alert" role="alert">{error}</p>}
      <div className="field"><label htmlFor={`url-${task.id}`}>Project link (GitHub or live site)</label>
        <input id={`url-${task.id}`} type="url" inputMode="url" required placeholder="https://github.com/you/project"
          value={url} onChange={(e) => setUrl(e.target.value)} /></div>
      <div className="field"><label htmlFor={`notes-${task.id}`}>Notes for your mentor (optional)</label>
        <textarea id={`notes-${task.id}`} maxLength={2000} value={notes} onChange={(e) => setNotes(e.target.value)} /></div>
      <button className="btn primary" disabled={busy}>{busy ? 'Sending…' : 'Submit for review'}</button>
    </form>
  )
}

export function Learn() {
  const { enrollmentId = '' } = useParams()
  const { data: tasks, error, reload } = useApi<TaskItem[]>(`/enrollments/${enrollmentId}/tasks`)
  const [rated, setRated] = useMyRatings('task')
  if (error) return <p className="alert">{error.message}</p>
  if (!tasks) return <p className="muted">Loading…</p>
  return (
    <div className="stack">
      <h1>Weekly tasks</h1>
      {tasks.map((t) => {
        const s = t.latest_submission
        const canSubmit = t.unlocked && (!s || s.status === 'changes_requested')
        return (
          <section key={t.id} id={`week-${t.week_no}`} className="card stack" style={{ gap: 8, opacity: t.unlocked ? 1 : 0.6 }}>
            <div className="row" style={{ justifyContent: 'space-between' }}>
              <span className="eyebrow">Week {t.week_no}</span>
              {s ? <span className={STATUS[s.status].cls}>{STATUS[s.status].label}</span> : !t.unlocked && <span className="chip gray">Locked</span>}
            </div>
            <h2 style={{ fontSize: 18 }}>{t.title}</h2>
            {t.tailored_reason && <p className="alert info small" style={{ margin: 0 }}>Tailored for you by your mentor: {t.tailored_reason}</p>}
            {t.brief && <p style={{ margin: 0 }}>{t.brief}</p>}
            {t.deliverables && <p className="small muted" style={{ margin: 0 }}><strong>Hand in:</strong> {t.deliverables}</p>}
            {s?.feedback && (
              <div className="alert info"><strong>Mentor feedback{s.score !== null ? ` (${s.score}/10)` : ''}:</strong> {s.feedback}</div>
            )}
            {s?.status === 'pending' && (
              <Link className="btn" to={`/viva/${s.id}`}>Explain your work (15 min)</Link>
            )}
            {s && s.url.startsWith('https://github.com/') && (
              <Link className="btn" to={`/project-map/${s.id}`}>See your project in 3D</Link>
            )}
            {canSubmit && <SubmitForm task={t} onDone={reload} />}
            {t.unlocked && (
              <Stars kind="task" id={t.id} value={rated[t.id]} label="How useful was this task?"
                onRated={(n) => setRated((m) => ({ ...m, [t.id]: n }))} />
            )}
          </section>
        )
      })}
    </div>
  )
}

type ResourceList = { current_week: number | null; done: number; total: number; items: Resource[] }
const KINDS = [['', 'All'], ['video', 'Videos'], ['cheat_sheet', 'Cheat sheets'], ['pdf', 'PDFs'], ['practice', 'Practice'], ['link', 'Links']]
const KIND_LABEL: Record<string, string> = { video: 'Video', cheat_sheet: 'Cheat sheet', pdf: 'PDF', practice: 'Practice', link: 'Link' }

export function Resources() {
  const { data: enrollments } = useApi<Enrollment[]>('/enrollments/me')
  const started = enrollments?.filter((e) => e.status === 'active' || e.status === 'completed') ?? []
  const [slug, setSlug] = useState('')
  const [kind, setKind] = useState('')
  const [q, setQ] = useState('')
  const track = slug || started[0]?.track_slug || ''
  const params = useMemo(() => new URLSearchParams({ track_slug: track, ...(kind && { kind }), ...(q && { q }) }).toString(), [track, kind, q])
  const { data, error, setData } = useApi<ResourceList>(track ? `/resources?${params}` : null)
  const [rated, setRated] = useMyRatings('resource', started.length > 0)

  const toggle = async (r: Resource) => {
    await api(`/resources/${r.id}/done`, { method: r.done ? 'DELETE' : 'PUT' })
    setData((d) => d && { ...d, done: d.done + (r.done ? -1 : 1), items: d.items.map((x) => (x.id === r.id ? { ...x, done: !x.done } : x)) })
  }

  if (enrollments && !started.length) return <p className="alert info">Resources open once your program has started.</p>
  return (
    <div className="stack">
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <h1>Resources</h1>
        {started.length > 1 && (
          <select aria-label="Track" value={track} onChange={(e) => setSlug(e.target.value)} style={{ width: 'auto' }}>
            {started.map((e) => <option key={e.id} value={e.track_slug}>{e.track_title}</option>)}
          </select>
        )}
      </div>
      <div className="field"><label htmlFor="rsearch" className="sr-only">Search resources</label>
        <input id="rsearch" type="search" placeholder="Search videos, notes, PDFs…" value={q} onChange={(e) => setQ(e.target.value)} /></div>
      <div className="row" role="group" aria-label="Filter by type">
        {KINDS.map(([value, label]) => (
          <button key={value} className={kind === value ? 'btn dark' : 'btn'} style={{ minHeight: 36, padding: '0 12px' }}
            aria-pressed={kind === value} onClick={() => setKind(value)}>{label}</button>
        ))}
      </div>
      {error && <p className="alert">{error.message}</p>}
      {data && <p className="small muted" style={{ margin: 0 }}>{data.done} of {data.total} done</p>}
      {data?.items.map((r) => (
        <div key={r.id} className="card row" style={{ padding: 12 }}>
          <div style={{ flex: 1, minWidth: 0 }}>
            <a href={r.url} target="_blank" rel="noopener noreferrer"><strong>{r.title}</strong></a>
            <div className="small muted">{KIND_LABEL[r.kind]}{r.week_no ? ` · Week ${r.week_no}` : ''}{r.minutes ? ` · ${r.minutes} min` : ''}{r.pages ? ` · ${r.pages} pages` : ''}</div>
          </div>
          <div className="stack" style={{ gap: 4, alignItems: 'flex-end' }}>
            <label className="check small"><input type="checkbox" checked={r.done} onChange={() => toggle(r)} />Done</label>
            <Stars kind="resource" id={r.id} value={rated[r.id]} label={`Rate ${r.title}`} compact
              onRated={(n) => setRated((m) => ({ ...m, [r.id]: n }))} />
          </div>
        </div>
      ))}
      {data && data.items.length === 0 && <p className="muted">No resources here yet.</p>}
    </div>
  )
}

type ChatOut = { answer: string; sources: string[]; remaining_today: number }
type Msg = { me: boolean; text: string; sources?: string[] }

export function MentorChat() {
  const { user } = useAuth()
  const { data: enrollments } = useApi<Enrollment[]>(user?.role === 'student' ? '/enrollments/me' : null)
  const started = enrollments?.find((e) => e.status === 'active' || e.status === 'completed')
  const [messages, setMessages] = useState<Msg[]>([])
  const [text, setText] = useState('')
  const [left, setLeft] = useState<number | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const endRef = useRef<HTMLDivElement>(null)
  useEffect(() => {
    // Braces matter: newer browsers return a Promise from scrollIntoView, and React must not get it back.
    endRef.current?.scrollIntoView?.({ block: 'end' })
  }, [messages])

  const send = async (e: FormEvent) => {
    e.preventDefault()
    if (!text.trim() || !started) return
    const question = text.trim()
    setMessages((m) => [...m, { me: true, text: question }])
    setText('')
    setBusy(true)
    setError('')
    try {
      const r = await api<ChatOut>('/ai/chat', { body: { track_slug: started.track_slug, message: question } })
      setMessages((m) => [...m, { me: false, text: r.answer, sources: r.sources }])
      setLeft(r.remaining_today)
    } catch (err) {
      setError((err as ApiError).message)
    } finally {
      setBusy(false)
    }
  }

  if (enrollments && !started) return <p className="alert info">The AI mentor opens once your program has started.</p>
  return (
    <div className="stack">
      <div><h1>AI mentor</h1><span className="small muted">{started?.track_title} · answers from your course notes</span></div>
      <div className="stack" aria-live="polite">
        {messages.length === 0 && <p className="muted">Ask about anything in this week's topic. I can explain and give hints, but I won't do graded tasks for you.</p>}
        {messages.map((m, i) => (
          <div key={i} className={`bubble ${m.me ? 'me' : 'ai'}`}>
            {m.text}
            {m.sources && m.sources.length > 0 && (
              <div className="row" style={{ marginTop: 8 }}><span className="small muted">Sources:</span>
                {m.sources.map((s) => <span key={s} className="chip">{s}</span>)}</div>
            )}
          </div>
        ))}
        {busy && <div className="bubble ai muted">Thinking…</div>}
        <div ref={endRef} />
      </div>
      {error && <p className="alert" role="alert">{error}</p>}
      <form className="row" onSubmit={send} style={{ flexWrap: 'nowrap' }}>
        <label htmlFor="ask" className="sr-only">Ask the AI mentor</label>
        <input id="ask" placeholder="Ask about your track…" maxLength={2000} value={text} onChange={(e) => setText(e.target.value)} />
        <button className="iconbtn" style={{ background: 'var(--accent)', borderColor: 'var(--accent)' }} aria-label="Send" disabled={busy}><Icon name="send" size={20} /></button>
      </form>
      {left !== null && <span className="small muted" style={{ textAlign: 'center' }}>{left} messages left today</span>}
    </div>
  )
}

export function Certificates() {
  const { data: enrollments } = useApi<Enrollment[]>('/enrollments/me')
  const { data: certs, reload } = useApi<Certificate[]>('/certificates/me')
  const [error, setError] = useState('')
  const completed = (enrollments ?? []).filter((e) => e.status === 'completed' && !certs?.some((c) => c.track_title === e.track_title))

  const claim = async (id: number) => {
    try {
      await api(`/certificates/claim/${id}`, { method: 'POST' })
      reload()
    } catch (e) {
      setError((e as ApiError).message)
    }
  }
  const download = async (c: Certificate) => {
    const res = await fetch(c.pdf_url, { headers: { Authorization: `Bearer ${getToken() ?? ''}` } })
    if (!res.ok) return setError('Could not download the certificate')
    const url = URL.createObjectURL(await res.blob())
    const a = document.createElement('a')
    a.href = url
    a.download = `InternForge-${c.code}.pdf`
    a.click()
    URL.revokeObjectURL(url)
  }

  return (
    <div className="stack">
      <h1>Your certificates</h1>
      {error && <p className="alert">{error}</p>}
      {completed.map((e) => (
        <div key={e.id} className="alert ok row" style={{ justifyContent: 'space-between' }}>
          <span>All {e.track_title} tasks approved. Well done!</span>
          <button className="btn primary" onClick={() => claim(e.id)}>Claim certificate</button>
        </div>
      ))}
      {certs?.length === 0 && completed.length === 0 && <p className="muted">Finish every weekly task to earn your certificate.</p>}
      {certs?.map((c) => (
        <article key={c.code} className="card stack" style={{ textAlign: 'center', alignItems: 'center' }}>
          <span className="eyebrow">Certificate of completion{c.revoked ? ' · revoked' : ''}</span>
          <h2 style={{ fontSize: 24 }}>{c.student_name}</h2>
          <p style={{ margin: 0 }}>completed the <strong>{c.track_title}</strong> {c.program} ({c.months} months)</p>
          <p className="small muted" style={{ margin: 0 }}>ID <code>{c.code}</code></p>
          {!c.revoked && (
            <div className="row" style={{ justifyContent: 'center' }}>
              <button className="btn primary" onClick={() => download(c)}><Icon name="download" size={18} />Download PDF</button>
              <a className="btn" href={c.linkedin_url} target="_blank" rel="noopener noreferrer">Add to LinkedIn</a>
              <Link className="btn" to={`/verify/${c.code}`}>Public page</Link>
            </div>
          )}
        </article>
      ))}
      <p className="small muted">A training certificate from InternForge. It is not a job offer or a government-approved qualification.</p>
    </div>
  )
}
