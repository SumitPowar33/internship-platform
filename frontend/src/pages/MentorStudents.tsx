import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api, ApiError } from '../api'
import { useApi } from '../useApi'
import { AdminNav } from './AdminPages'

type Row = {
  enrollment_id: number; student_name: string; track_title: string; status: string; current_week: number; total_weeks: number
  approved: number; waiting_review: number; average_score: number | null; streak: number; last_active: string | null
  days_inactive: number | null; needs_attention: boolean; reason: string
}
type Week = { week_no: number; title: string; unlocked: boolean; status: string; attempts: number; score: number | null; viva: string | null; ai_use: string | null }

const WEEK_STATUS: Record<string, [string, string]> = {
  approved: ['Approved', 'chip ok'], pending: ['Waiting for review', 'chip gray'],
  changes_requested: ['Changes requested', 'chip warn'], not_started: ['Not started', 'chip gray'],
}

function lastSeen(r: Row) {
  if (r.days_inactive === null) return 'No activity yet'
  if (r.days_inactive === 0) return 'Active today'
  return `Last active ${r.days_inactive} day${r.days_inactive > 1 ? 's' : ''} ago`
}

export function MentorStudents() {
  const { data, error } = useApi<Row[]>('/mentor/students')
  if (error) return <p className="alert">{error.message}</p>
  if (!data) return <p className="muted">Loading…</p>
  const flagged = data.filter((r) => r.needs_attention).length
  return (
    <div className="stack">
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <h1>My students</h1>
        <Link to="/staff/resources" className="small">Manage resources</Link>
      </div>
      {flagged > 0 && <p className="alert info">{flagged} student{flagged > 1 ? 's need' : ' needs'} a check-in.</p>}
      {data.length === 0 && <p className="muted">No students assigned yet.</p>}
      {data.map((r) => (
        <Link key={r.enrollment_id} to={`/mentor/students/${r.enrollment_id}`} className="card stack" style={{ gap: 6, color: 'inherit' }}>
          <div className="row" style={{ justifyContent: 'space-between' }}>
            <strong>{r.student_name}</strong>
            {r.needs_attention && <span className="chip warn">Needs attention</span>}
          </div>
          <span className="small muted">{r.track_title} · week {r.current_week} of {r.total_weeks} · {r.approved} approved
            {r.waiting_review ? ` · ${r.waiting_review} to review` : ''}{r.average_score !== null ? ` · avg ${r.average_score}/10` : ''}</span>
          <span className="small">{lastSeen(r)}{r.streak > 1 ? ` · ${r.streak}-day streak` : ''}</span>
          {r.reason && <span className="small" style={{ color: 'var(--warn)' }}>{r.reason}</span>}
        </Link>
      ))}
    </div>
  )
}

export function MentorStudentDetail() {
  const { enrollmentId = '' } = useParams()
  const { data, error } = useApi<Row & { weeks: Week[] }>(`/mentor/students/${enrollmentId}`)
  if (error) return <p className="alert">{error.message}</p>
  if (!data) return <p className="muted">Loading…</p>
  return (
    <div className="stack">
      <Link to="/mentor/students" className="small">All students</Link>
      <h1>{data.student_name}</h1>
      <p className="muted" style={{ margin: 0 }}>{data.track_title} · week {data.current_week} of {data.total_weeks} · {lastSeen(data)}</p>
      {data.reason && <p className="alert info">{data.reason}</p>}
      <ol className="card" style={{ listStyle: 'none', margin: 0, padding: 0 }}>
        {data.weeks.map((w, i) => {
          const [label, cls] = WEEK_STATUS[w.status]
          return (
            <li key={w.week_no} className="row" style={{ justifyContent: 'space-between', padding: '10px 14px', borderTop: i ? '1px solid var(--line)' : 0, opacity: w.unlocked ? 1 : 0.6 }}>
              <span className="small"><strong>Week {w.week_no}</strong> · {w.title}
                {w.attempts > 1 ? ` · ${w.attempts} attempts` : ''}{w.viva === 'answered' ? ' · viva done' : ''}</span>
              <span className={cls}>{w.score !== null ? `${w.score}/10` : label}</span>
            </li>
          )
        })}
      </ol>
    </div>
  )
}

type Summary = { kind: string; target_id: number; title: string; track: string; week_no: number | null; average: number; count: number; low_count: number; comments: string[] }

export function AdminRatings() {
  const { data, error } = useApi<Summary[]>('/admin/ratings')
  return (
    <div className="stack">
      <AdminNav />
      <h1>Ratings</h1>
      <p className="muted small" style={{ margin: 0 }}>Lowest rated first. Comments are anonymous.</p>
      {error && <p className="alert">{error.message}</p>}
      {data?.length === 0 && <p className="muted">No ratings yet.</p>}
      {data?.map((r) => (
        <div key={`${r.kind}-${r.target_id}`} className="card stack" style={{ gap: 4 }}>
          <div className="row" style={{ justifyContent: 'space-between' }}>
            <strong>{r.title}</strong><span className={r.average < 3 ? 'chip warn' : 'chip ok'}>{r.average.toFixed(1)} / 5</span>
          </div>
          <span className="small muted">{r.kind === 'task' ? 'Task' : 'Resource'} · {r.track}{r.week_no ? ` · week ${r.week_no}` : ''} · {r.count} rating{r.count > 1 ? 's' : ''}{r.low_count ? ` · ${r.low_count} low` : ''}</span>
          {r.comments.map((c, i) => <q key={i} className="small">{c}</q>)}
        </div>
      ))}
    </div>
  )
}

type SecondReview = { id: number; track_title: string; week_no: number; task_title: string; brief: string; url: string; notes: string }

/** Blind second reviews: shown above the review queue when a mentor has any. */
export function SecondReviews() {
  const { data, reload } = useApi<SecondReview[]>('/mentor/second-reviews')
  const [scores, setScores] = useState<Record<number, string>>({})
  const [msg, setMsg] = useState('')
  if (!data || data.length === 0) return null
  const send = async (id: number) => {
    setMsg('')
    try {
      await api(`/mentor/second-reviews/${id}`, { body: { score: Number(scores[id]), note: '' } })
      reload()
    } catch (err) {
      setMsg((err as ApiError).message)
    }
  }
  return (
    <section className="card stack" style={{ gap: 8 }} aria-label="Blind second reviews">
      <strong>Blind second reviews ({data.length})</strong>
      <p className="small muted" style={{ margin: 0 }}>A few reviews are checked by a second mentor to keep grading fair. You don't see the first score or the student, and your score doesn't change their result.</p>
      {data.map((r) => (
        <div key={r.id} className="stack" style={{ gap: 4, borderTop: '1px solid var(--line)', paddingTop: 8 }}>
          <span className="small">{r.track_title} · Week {r.week_no}: {r.task_title}</span>
          <a className="small" href={r.url} target="_blank" rel="noopener noreferrer nofollow">{r.url}</a>
          <div className="row">
            <label htmlFor={`sr-${r.id}`} className="small">Your score (0–10)</label>
            <input id={`sr-${r.id}`} type="number" min={0} max={10} value={scores[r.id] ?? ''} style={{ width: 80 }}
              onChange={(e) => setScores((s) => ({ ...s, [r.id]: e.target.value }))} />
            <button className="btn" disabled={scores[r.id] === undefined || scores[r.id] === ''} onClick={() => send(r.id)}>Save</button>
          </div>
        </div>
      ))}
      {msg && <p className="alert" role="alert">{msg}</p>}
    </section>
  )
}

type MentorStat = {
  mentor_id: number; name: string; reviews: number; average_score: number | null; changes_rate: number | null
  median_hours: number | null; checks_done: number; average_gap: number | null; label: string
}

export function AdminMentorStats() {
  const { data, error } = useApi<MentorStat[]>('/admin/mentor-stats')
  return (
    <div className="stack">
      <AdminNav />
      <h1>Mentor fairness</h1>
      <p className="muted small" style={{ margin: 0 }}>About 5% of reviews get a blind second score from another mentor. “Gap” is the mentor's score minus the second score: above +1.5 is lenient, below −1.5 is harsh (after 3 checks).</p>
      {error && <p className="alert">{error.message}</p>}
      {data?.map((m) => (
        <div key={m.mentor_id} className="card stack" style={{ gap: 4 }}>
          <div className="row" style={{ justifyContent: 'space-between' }}>
            <strong>{m.name}</strong>
            <span className={m.label === 'consistent' ? 'chip ok' : m.label === 'not enough data' ? 'chip gray' : 'chip warn'}>{m.label}</span>
          </div>
          <span className="small muted">{m.reviews} reviews{m.average_score !== null ? ` · avg ${m.average_score}/10` : ''}
            {m.changes_rate !== null ? ` · ${Math.round(m.changes_rate * 100)}% changes asked` : ''}
            {m.median_hours !== null ? ` · median ${m.median_hours} h to review` : ''}</span>
          <span className="small">{m.checks_done} second reviews{m.average_gap !== null ? ` · gap ${m.average_gap > 0 ? '+' : ''}${m.average_gap}` : ''}</span>
        </div>
      ))}
    </div>
  )
}
