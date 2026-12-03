import { useEffect, useState, type FormEvent } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api, ApiError } from '../api'
import { useApi } from '../useApi'

export type Viva = {
  status: 'open' | 'answered' | 'unsupported' | 'failed'
  mode: 'code' | 'project'
  note: string
  repo: string | null
  commit_sha: string | null
  time_limit_minutes: number
  expires_at: string | null
  questions: { path: string; start_line: number; code: string; question: string }[]
  answers: string[] | null
  ai_use: 'none' | 'some' | 'most' | null
  ai_use_note: string
  ai_score?: number | null
  ai_feedback?: string | null
}

export const AI_USE: Record<string, string> = {
  none: 'I wrote it myself',
  some: 'AI helped with parts',
  most: 'AI wrote most of it',
}

function useCountdown(until: string | null) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (!until) return
    const t = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(t)
  }, [until])
  if (!until) return null
  return Math.max(0, Math.floor((new Date(until).getTime() - now) / 1000))
}

/** Student: explain your own code. Three questions on snippets from the submitted repo. */
export function VivaPage() {
  const { submissionId = '' } = useParams()
  const [viva, setViva] = useState<Viva | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [answers, setAnswers] = useState<string[]>([])
  const [aiUse, setAiUse] = useState('')
  const [aiNote, setAiNote] = useState('')
  const left = useCountdown(viva?.status === 'open' ? viva.expires_at : null)

  useEffect(() => {
    const ctrl = new AbortController()
    api<Viva>(`/submissions/${submissionId}/viva`, { signal: ctrl.signal })
      .then((v) => { setViva(v); setAnswers(v.questions.map(() => '')) })
      .catch((e: unknown) => {
        if ((e as Error).name !== 'AbortError' && !(e instanceof ApiError && e.status === 404)) setError((e as Error).message)
      })
    return () => ctrl.abort()
  }, [submissionId])

  const start = async () => {
    setBusy(true)
    setError('')
    try {
      const v = await api<Viva>(`/submissions/${submissionId}/viva/start`, { method: 'POST' })
      setViva(v)
      setAnswers(v.questions.map(() => ''))
    } catch (e) {
      setError((e as ApiError).message)
    } finally {
      setBusy(false)
    }
  }

  const send = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      setViva(await api<Viva>(`/submissions/${submissionId}/viva/answer`, { body: { answers, ai_use: aiUse, ai_use_note: aiNote } }))
    } catch (err) {
      setError((err as ApiError).message)
    } finally {
      setBusy(false)
    }
  }

  const back = <Link to="/dashboard" className="small">Back to dashboard</Link>

  if (!viva || viva.status === 'failed') {
    return (
      <div className="stack">
        <h1>Explain your code</h1>
        <p>You answer 3 short questions about the work you submitted. You get {viva?.time_limit_minutes ?? 15} minutes
          and one attempt. Answer in your own words; your mentor reads your answers with your project.</p>
        <ul className="small muted">
          <li>GitHub repo: the questions are about real pieces of your code (also notebooks, Dockerfiles, YAML and Terraform), from the exact commit you submitted.</li>
          <li>Live site, dashboard, report or private repo: the questions are about how you built it and the choices you made.</li>
          <li>You also tell us honestly how much AI helped. Using AI is allowed; hiding it is not.</li>
          <li>The AI never approves or rejects. Your mentor decides.</li>
        </ul>
        {viva?.status === 'failed' && <p className="alert">{viva.note}</p>}
        {error && <p className="alert" role="alert">{error}</p>}
        <button className="btn primary" onClick={start} disabled={busy}>{busy ? 'Reading your code…' : viva ? 'Try again' : 'Start (15 minutes)'}</button>
        {back}
      </div>
    )
  }

  if (viva.status === 'unsupported') {
    return (
      <div className="stack">
        <h1>Explain your code</h1>
        <p className="alert info">{viva.note}</p>
        {back}
      </div>
    )
  }

  if (viva.status === 'answered') {
    return (
      <div className="stack">
        <h1>Answers sent</h1>
        <p className="alert ok">Your mentor will read your answers with your project. AI use: {AI_USE[viva.ai_use ?? 'none']}.</p>
        {viva.questions.map((q, i) => (
          <section key={i} className="card stack" style={{ gap: 6 }}>
            {q.path && <span className="small muted">{q.path} · line {q.start_line}</span>}
            <strong>{q.question}</strong>
            <p style={{ margin: 0, whiteSpace: 'pre-wrap' }}>{viva.answers?.[i]}</p>
          </section>
        ))}
        {back}
      </div>
    )
  }

  const expired = left === 0
  const mm = left === null ? '' : `${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')}`
  return (
    <form className="stack" onSubmit={send}>
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <h1>Explain your code</h1>
        <span className={expired ? 'chip warn' : 'chip gray'} aria-live="polite">{expired ? 'Time is up' : `${mm} left`}</span>
      </div>
      {viva.commit_sha && <span className="small muted">Commit {viva.commit_sha.slice(0, 7)}</span>}
      {viva.mode === 'project' && viva.note && <p className="alert info small" style={{ margin: 0 }}>{viva.note}</p>}
      {error && <p className="alert" role="alert">{error}</p>}
      {viva.questions.map((q, i) => (
        <section key={i} className="card stack" style={{ gap: 6 }}>
          {q.path && <span className="small muted">{q.path} · line {q.start_line}</span>}
          {q.code && <pre className="code" style={{ overflowX: 'auto', margin: 0 }}><code>{q.code}</code></pre>}
          <label htmlFor={`a-${i}`}><strong>{q.question}</strong></label>
          <textarea id={`a-${i}`} required maxLength={1500} value={answers[i] ?? ''}
            onChange={(e) => setAnswers((a) => a.map((x, j) => (j === i ? e.target.value : x)))} />
        </section>
      ))}
      <fieldset className="card stack" style={{ gap: 6 }}>
        <legend><strong>How much did AI help with this project?</strong></legend>
        {Object.entries(AI_USE).map(([k, label]) => (
          <label key={k} className="row" style={{ gap: 8 }}>
            <input type="radio" name="ai_use" value={k} checked={aiUse === k} onChange={() => setAiUse(k)} required /> {label}
          </label>
        ))}
        <label htmlFor="ai-note" className="small">What did AI help with? (optional)</label>
        <input id="ai-note" maxLength={600} value={aiNote} onChange={(e) => setAiNote(e.target.value)} />
      </fieldset>
      <button className="btn primary" disabled={busy || expired}>{busy ? 'Sending…' : 'Send answers'}</button>
    </form>
  )
}

/** Mentor: the student's viva next to the review form. The AI score is only a hint. */
export function VivaReview({ submissionId }: { submissionId: number }) {
  const { data, error } = useApi<Viva>(`/submissions/${submissionId}/viva`)
  if (error) return <p className="small muted">No viva answers yet.</p>
  if (!data) return <p className="small muted">Loading viva…</p>
  if (data.status !== 'answered') return <p className="small muted">Viva: {data.status}{data.note ? ` (${data.note})` : ''}</p>
  return (
    <div className="stack" style={{ gap: 6 }}>
      <span className="small muted">{data.mode === 'project' ? 'Project viva (no readable code)' : `Code viva on ${data.repo} @${data.commit_sha?.slice(0, 7)}`}</span>
      {data.questions.map((q, i) => (
        <div key={i} className="stack" style={{ gap: 4 }}>
          {q.path && <span className="small muted">{q.path} · line {q.start_line}</span>}
          {q.code && <pre className="code" style={{ overflowX: 'auto', margin: 0 }}><code>{q.code}</code></pre>}
          <strong className="small">{q.question}</strong>
          <p className="small" style={{ margin: 0, whiteSpace: 'pre-wrap' }}>{data.answers?.[i]}</p>
        </div>
      ))}
      <p className="small" style={{ margin: 0 }}><strong>AI use:</strong> {AI_USE[data.ai_use ?? 'none']}{data.ai_use_note ? `: ${data.ai_use_note}` : ''}</p>
      {data.ai_score != null && (
        <p className="alert info small" style={{ margin: 0 }}>AI draft score {data.ai_score}/10. {data.ai_feedback} (A hint only; you decide.)</p>
      )}
    </div>
  )
}
