import { useState, type FormEvent } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api, ApiError } from '../api'
import { useAuth } from '../auth'
import { useApi } from '../useApi'

type Row = { id: number; name: string; track_title: string; repo_url: string; ends_on: string | null; members: number; done: number; total: number }
type Member = { user_id: number; name: string; is_me: boolean; tickets_done: number; reviews_done: number }
type Ticket = {
  id: number; title: string; body: string; status: 'todo' | 'doing' | 'review' | 'done'; assignee: string | null; assignee_id: number | null
  reviewer: string | null; reviewer_id: number | null; pr_url: string | null; review_note: string
}
type Squad = Row & { goal: string; mentor_name: string | null; can_manage: boolean; member_list: Member[]; tickets: Ticket[] }
type Student = { user_id: number; student_name: string; track_slug: string; track_title: string; status: string }

const COLUMNS: [Ticket['status'], string][] = [['todo', 'To do'], ['doing', 'In progress'], ['review', 'In review'], ['done', 'Done']]

export function SquadList() {
  const { user } = useAuth()
  const staff = user?.role === 'mentor' || user?.role === 'admin'
  const { data, error, reload } = useApi<Row[]>('/squads')
  return (
    <div className="stack">
      <h1>Squads</h1>
      <p className="muted small" style={{ margin: 0 }}>Work like a real software team: one shared GitHub repo, tickets, pull requests and reviewing each other's code.</p>
      {staff && <CreateSquad onDone={reload} />}
      {error && <p className="alert">{error.message}</p>}
      {data?.length === 0 && <p className="muted">{staff ? 'No squads yet.' : 'You are not in a squad yet. Your mentor will add you to one.'}</p>}
      {data?.map((s) => (
        <Link key={s.id} to={`/squads/${s.id}`} className="card stack" style={{ gap: 4, color: 'inherit' }}>
          <strong>{s.name}</strong>
          <span className="small muted">{s.track_title} · {s.members} members · {s.done} of {s.total} tickets done{s.ends_on ? ` · ends ${s.ends_on}` : ''}</span>
          <div className="progress" aria-hidden="true"><span style={{ width: `${s.total ? (s.done / s.total) * 100 : 0}%` }} /></div>
        </Link>
      ))}
    </div>
  )
}

function CreateSquad({ onDone }: { onDone: () => void }) {
  const { data: students } = useApi<Student[]>('/mentor/students')
  const [open, setOpen] = useState(false)
  const [name, setName] = useState('')
  const [repo, setRepo] = useState('')
  const [goal, setGoal] = useState('')
  const [picked, setPicked] = useState<number[]>([])
  const [error, setError] = useState('')
  if (!open) return <button className="btn" onClick={() => setOpen(true)}>Create a squad</button>
  const active = (students ?? []).filter((s) => s.status === 'active')
  const track = active.find((s) => s.user_id === picked[0])?.track_slug
  const send = async (e: FormEvent) => {
    e.preventDefault()
    setError('')
    try {
      await api('/squads', { body: { track_slug: track, name, goal, repo_url: repo, member_ids: picked } })
      setOpen(false); onDone()
    } catch (err) {
      setError((err as ApiError).message)
    }
  }
  return (
    <form className="card stack" onSubmit={send}>
      <label htmlFor="sname">Squad name</label>
      <input id="sname" required minLength={3} maxLength={80} value={name} onChange={(e) => setName(e.target.value)} />
      <label htmlFor="srepo">Shared GitHub repository</label>
      <input id="srepo" type="url" required value={repo} onChange={(e) => setRepo(e.target.value)} placeholder="https://github.com/team/project" />
      <label htmlFor="sgoal">What will they build? (optional)</label>
      <input id="sgoal" maxLength={1000} value={goal} onChange={(e) => setGoal(e.target.value)} />
      <fieldset style={{ border: 0, padding: 0, margin: 0 }}>
        <legend>Members (2 to 4, same track)</legend>
        {active.map((s) => {
          const other = track && s.track_slug !== track
          return (
            <label key={s.user_id} className="check" style={{ opacity: other ? 0.5 : 1 }}>
              <input type="checkbox" disabled={!!other || (!picked.includes(s.user_id) && picked.length >= 4)} checked={picked.includes(s.user_id)}
                onChange={(e) => setPicked((p) => (e.target.checked ? [...p, s.user_id] : p.filter((x) => x !== s.user_id)))} />
              {s.student_name} · {s.track_title}
            </label>
          )
        })}
      </fieldset>
      {error && <p className="alert" role="alert">{error}</p>}
      <div className="row"><button className="btn primary" disabled={picked.length < 2}>Create squad</button><button type="button" className="btn" onClick={() => setOpen(false)}>Cancel</button></div>
    </form>
  )
}

export function SquadBoard() {
  const { squadId = '' } = useParams()
  const { data: s, error, setData } = useApi<Squad>(`/squads/${squadId}`)
  const [msg, setMsg] = useState('')
  if (error) return <p className="alert">{error.message}</p>
  if (!s) return <p className="muted">Loading…</p>
  const me = s.member_list.find((m) => m.is_me)

  const call = async (path: string, body: unknown, method = 'PATCH') => {
    setMsg('')
    try {
      setData(await api<Squad>(`/squads/${s.id}${path}`, { method, body }))
    } catch (err) {
      setMsg((err as ApiError).message)
    }
  }

  return (
    <div className="stack">
      <Link to="/squads" className="small">All squads</Link>
      <h1>{s.name}</h1>
      <p className="muted small" style={{ margin: 0 }}>{s.track_title}{s.mentor_name ? ` · Tech lead: ${s.mentor_name}` : ''} · <a href={s.repo_url} target="_blank" rel="noopener noreferrer">Repository</a></p>
      {s.goal && <p style={{ margin: 0 }}>{s.goal}</p>}
      <ul className="row" style={{ listStyle: 'none', padding: 0, margin: 0, gap: 6 }} aria-label="Members">
        {s.member_list.map((m) => (
          <li key={m.user_id} className="chip gray">{m.name}{m.is_me ? ' (you)' : ''} · {m.tickets_done} done · {m.reviews_done} reviews</li>
        ))}
      </ul>
      {msg && <p className="alert" role="alert">{msg}</p>}
      {s.can_manage && <ManageTickets squad={s} onSaved={setData} />}
      {COLUMNS.map(([col, label]) => {
        const items = s.tickets.filter((t) => t.status === col)
        return (
          <section key={col} className="stack" style={{ gap: 8 }} aria-label={label}>
            <h2 style={{ fontSize: 16 }}>{label} ({items.length})</h2>
            {items.map((t) => (
              <TicketCard key={t.id} t={t} me={me} canManage={s.can_manage} repo={s.repo_url}
                act={(body) => call(`/tickets/${t.id}`, body)} review={(body) => call(`/tickets/${t.id}/review`, body, 'POST')} />
            ))}
          </section>
        )
      })}
    </div>
  )
}

function TicketCard({ t, me, canManage, repo, act, review }: {
  t: Ticket; me?: Member; canManage: boolean; repo: string
  act: (body: object) => void; review: (body: object) => void
}) {
  const [pr, setPr] = useState(t.pr_url ?? '')
  const [note, setNote] = useState('')
  const mine = !!me && t.assignee_id === me.user_id
  const reviewing = t.status === 'review' && (!!me && t.reviewer_id === me.user_id || canManage)
  return (
    <article className="card stack" style={{ gap: 6 }}>
      <strong>{t.title}</strong>
      {t.body && <p className="small muted" style={{ margin: 0, whiteSpace: 'pre-wrap' }}>{t.body}</p>}
      <span className="small">{t.assignee ? `On it: ${t.assignee}` : 'Nobody yet'}{t.reviewer ? ` · Reviewer: ${t.reviewer}` : ''}</span>
      {t.pr_url && <a className="small" href={t.pr_url} target="_blank" rel="noopener noreferrer">Pull request</a>}
      {t.review_note && <p className="alert info small" style={{ margin: 0 }}>Review: {t.review_note}</p>}
      {me && t.status === 'todo' && !t.assignee_id && <button className="btn" onClick={() => act({ take: true, status: 'doing' })}>Take this ticket</button>}
      {mine && t.status === 'doing' && (
        <div className="stack" style={{ gap: 6 }}>
          <label htmlFor={`pr-${t.id}`} className="small">Pull request link</label>
          <input id={`pr-${t.id}`} type="url" value={pr} onChange={(e) => setPr(e.target.value)} placeholder={`${repo}/pull/1`} />
          <div className="row">
            <button className="btn primary" onClick={() => act({ pr_url: pr, status: 'review' })}>Ask for review</button>
            <button className="btn" onClick={() => act({ take: false })}>Give it back</button>
          </div>
        </div>
      )}
      {reviewing && (
        <div className="stack" style={{ gap: 6 }}>
          <label htmlFor={`note-${t.id}`} className="small">Review note</label>
          <textarea id={`note-${t.id}`} value={note} onChange={(e) => setNote(e.target.value)} style={{ minHeight: 70 }} />
          <div className="row">
            <button className="btn primary" onClick={() => review({ approve: true, note })}>Approve</button>
            <button className="btn" onClick={() => review({ approve: false, note })}>Request changes</button>
          </div>
        </div>
      )}
    </article>
  )
}

function ManageTickets({ squad, onSaved }: { squad: Squad; onSaved: (s: Squad) => void }) {
  const [week, setWeek] = useState('1')
  const [drafts, setDrafts] = useState<{ title: string; body: string; keep: boolean }[]>([])
  const [title, setTitle] = useState('')
  const [msg, setMsg] = useState('')
  const [busy, setBusy] = useState(false)
  const draft = async () => {
    setBusy(true); setMsg('')
    try {
      const rows = await api<{ title: string; body: string }[]>(`/squads/${squad.id}/tickets/draft`, { body: { week_no: Number(week) } })
      setDrafts(rows.map((r) => ({ ...r, keep: true })))
    } catch (err) {
      setMsg((err as ApiError).message)
    } finally {
      setBusy(false)
    }
  }
  const add = async (items: { title: string; body: string }[]) => {
    setMsg('')
    try {
      onSaved(await api<Squad>(`/squads/${squad.id}/tickets`, { body: items }))
      setDrafts([]); setTitle('')
    } catch (err) {
      setMsg((err as ApiError).message)
    }
  }
  return (
    <section className="card stack" style={{ gap: 8 }} aria-label="Plan tickets">
      <strong>Plan the sprint</strong>
      <div className="row">
        <label htmlFor="dweek" className="small">Week</label>
        <input id="dweek" type="number" min={1} max={52} value={week} onChange={(e) => setWeek(e.target.value)} style={{ width: 80 }} />
        <button className="btn" disabled={busy} onClick={draft}>{busy ? 'Drafting…' : 'AI product manager: draft tickets'}</button>
      </div>
      {drafts.length > 0 && (
        <div className="stack" style={{ gap: 6 }}>
          <span className="small muted">AI drafts. Untick any you don't want; you decide what goes on the board.</span>
          {drafts.map((d, i) => (
            <label key={i} className="check small">
              <input type="checkbox" checked={d.keep} onChange={(e) => setDrafts((ds) => ds.map((x, j) => (j === i ? { ...x, keep: e.target.checked } : x)))} />
              {d.title}
            </label>
          ))}
          <button className="btn primary" onClick={() => add(drafts.filter((d) => d.keep).map(({ title: t, body }) => ({ title: t, body })))}
            disabled={!drafts.some((d) => d.keep)}>Add selected tickets</button>
        </div>
      )}
      <div className="row">
        <label htmlFor="ntitle" className="sr-only">New ticket title</label>
        <input id="ntitle" placeholder="Or write a ticket yourself" value={title} onChange={(e) => setTitle(e.target.value)} style={{ flex: 1 }} />
        <button className="btn" disabled={title.trim().length < 3} onClick={() => add([{ title, body: '' }])}>Add</button>
      </div>
      {msg && <p className="alert" role="alert">{msg}</p>}
    </section>
  )
}
