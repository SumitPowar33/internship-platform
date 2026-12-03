import { useState } from 'react'
import { api, ApiError, inr, type Enrollment } from '../api'
import { useApi } from '../useApi'
import { AdminNav } from './AdminPages'
import { AI_USE, VivaReview } from './Viva'
import { SecondReviews } from './MentorStudents'

type QueueItem = {
  submission_id: number; enrollment_id: number; student_name: string; track_title: string; week_no: number
  task_title: string; url: string; notes: string; attempt_no: number; submitted_at: string
  viva_status?: string | null; viva_ai_score?: number | null; ai_use?: string | null
}

function ReviewCard({ item, onDone }: { item: QueueItem; onDone: () => void }) {
  const [score, setScore] = useState(8)
  const [feedback, setFeedback] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [showViva, setShowViva] = useState(false)

  const draft = async () => {
    setBusy(true)
    try {
      const r = await api<{ draft: string }>(`/mentor/submissions/${item.submission_id}/ai-draft`, { method: 'POST' })
      setFeedback(r.draft)
    } catch (e) {
      setError((e as ApiError).message)
    } finally {
      setBusy(false)
    }
  }
  const send = async (decision: 'approved' | 'changes_requested') => {
    setBusy(true)
    setError('')
    try {
      await api(`/mentor/submissions/${item.submission_id}/review`, { body: { score, feedback, decision } })
      onDone()
    } catch (e) {
      setError((e as ApiError).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <article className="card stack" style={{ gap: 8 }}>
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <strong>{item.student_name}</strong>
        <span className="chip gray">{item.attempt_no > 1 ? `Attempt ${item.attempt_no}` : 'First attempt'}</span>
      </div>
      <span className="small muted">{item.track_title} · Week {item.week_no}: {item.task_title}</span>
      <a href={item.url} target="_blank" rel="noopener noreferrer nofollow">{item.url}</a>
      {item.notes && <p className="small" style={{ margin: 0 }}><strong>Student notes:</strong> {item.notes}</p>}
      {item.viva_status === 'answered' ? (
        <div className="stack" style={{ gap: 6 }}>
          <div className="row">
            <span className="chip gray">Viva answered</span>
            {item.ai_use && <span className="chip gray">{AI_USE[item.ai_use]}</span>}
            {item.viva_ai_score != null && <span className="chip gray">AI hint {item.viva_ai_score}/10</span>}
          </div>
          <button className="btn" onClick={() => setShowViva((v) => !v)}>{showViva ? 'Hide viva answers' : 'Show viva answers'}</button>
          {showViva && <VivaReview submissionId={item.submission_id} />}
        </div>
      ) : (
        <span className="small muted">{item.viva_status ? `Viva: ${item.viva_status}` : 'No viva yet'}</span>
      )}
      {error && <p className="alert" role="alert">{error}</p>}
      <div className="field">
        <label htmlFor={`score-${item.submission_id}`}>Score: {score}/10</label>
        <input id={`score-${item.submission_id}`} type="range" min={0} max={10} value={score} onChange={(e) => setScore(Number(e.target.value))} />
      </div>
      <div className="field">
        <label htmlFor={`fb-${item.submission_id}`}>Feedback for the student</label>
        <textarea id={`fb-${item.submission_id}`} value={feedback} minLength={10} maxLength={4000} onChange={(e) => setFeedback(e.target.value)} />
      </div>
      <button className="btn" onClick={draft} disabled={busy}>Draft feedback with AI</button>
      <div className="row">
        <button className="btn" style={{ flex: 1 }} disabled={busy || feedback.trim().length < 10} onClick={() => send('changes_requested')}>Request changes</button>
        <button className="btn primary" style={{ flex: 1 }} disabled={busy || feedback.trim().length < 10} onClick={() => send('approved')}>Approve</button>
      </div>
      <span className="small muted">The AI only drafts. You decide the score and send it.</span>
    </article>
  )
}

export function MentorQueue() {
  const { data, error, reload, loading } = useApi<QueueItem[]>('/mentor/queue')
  return (
    <div className="stack">
      <h1>Review queue</h1>
      <SecondReviews />
      {loading && <p className="muted">Loading…</p>}
      {error && <p className="alert">{error.message}</p>}
      {data?.length === 0 && <p className="alert ok">All caught up. No submissions waiting.</p>}
      {data?.map((item) => <ReviewCard key={item.submission_id} item={item} onDone={reload} />)}
    </div>
  )
}

type Stats = {
  students: number; mentors: number; enrollments: Record<string, number>; revenue_inr: number
  pending_reviews: number; certificates_issued: number; quiz_attempts: number
}

export function Admin() {
  const { data: stats } = useApi<Stats>('/admin/stats')
  const { data: pending, reload } = useApi<Enrollment[]>('/admin/enrollments?status=pending_payment')
  const [msg, setMsg] = useState('')

  const activate = async (id: number) => {
    try {
      await api(`/admin/enrollments/${id}/activate`, { method: 'POST', body: {} })
      setMsg('Enrolment activated. The student has been notified.')
      reload()
    } catch (e) {
      setMsg((e as ApiError).message)
    }
  }

  const tiles: [string, string | number][] = stats ? [
    ['Students', stats.students], ['Active', stats.enrollments.active], ['Completed', stats.enrollments.completed],
    ['Revenue', inr(stats.revenue_inr)], ['Pending reviews', stats.pending_reviews], ['Certificates', stats.certificates_issued],
  ] : []
  return (
    <div className="stack">
      <AdminNav />
      <h1>Admin</h1>
      <div className="grid2 grid3">
        {tiles.map(([label, value]) => (
          <div key={label} className="card"><span className="small muted">{label}</span><div style={{ fontFamily: 'var(--font-head)', fontSize: 26, fontWeight: 700 }}>{value}</div></div>
        ))}
      </div>
      <h2 style={{ fontSize: 18 }}>Waiting for payment confirmation</h2>
      {msg && <p className="alert ok" role="status">{msg}</p>}
      {pending?.length === 0 && <p className="muted">Nothing waiting.</p>}
      {pending?.map((e) => (
        <div key={e.id} className="card row" style={{ justifyContent: 'space-between' }}>
          <span><strong>{e.track_title}</strong> · {e.months} months · {inr(e.price_inr)}<br /><span className="small muted">Enrolment #{e.id}</span></span>
          <button className="btn primary" onClick={() => activate(e.id)}>Confirm payment</button>
        </div>
      ))}
    </div>
  )
}
