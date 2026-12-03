import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api, ApiError } from '../api'

type Question = { id: number; text: string; options: string[] }
type Start = { attempt_id: number; track_slug: string; time_limit_minutes: number; expires_at: string; questions: Question[] }
type Result = { score: number; total: number; percent: number; level: string; message: string }

const LEVEL = { beginner: 'Beginner', intermediate: 'Intermediate', advanced: 'Advanced' } as Record<string, string>

function useCountdown(until: string | null) {
  const [left, setLeft] = useState<number | null>(null)
  useEffect(() => {
    if (!until) return
    const tick = () => setLeft(Math.max(0, Math.floor((new Date(until).getTime() - Date.now()) / 1000)))
    tick()
    const id = setInterval(tick, 1000)
    return () => clearInterval(id)
  }, [until])
  return left
}

export function SkillTest() {
  const { slug = '' } = useParams()
  const [test, setTest] = useState<Start | null>(null)
  const [answers, setAnswers] = useState<(number | null)[]>([])
  const [index, setIndex] = useState(0)
  const [result, setResult] = useState<Result | null>(null)
  const [error, setError] = useState('')
  const left = useCountdown(test?.expires_at ?? null)

  useEffect(() => {
    api<Start>(`/tests/${slug}/start`, { method: 'POST' })
      .then((t) => {
        setTest(t)
        setAnswers(t.questions.map(() => null))
      })
      .catch((e: ApiError) => setError(e.message))
  }, [slug])

  const submit = async () => {
    if (!test) return
    try {
      setResult(await api<Result>(`/tests/attempts/${test.attempt_id}/submit`, { body: { answers } }))
    } catch (e) {
      setError((e as ApiError).message)
    }
  }

  if (error) return <p className="alert" role="alert">{error}</p>
  if (result)
    return (
      <div className="stack">
        <section className="hero">
          <span className="eyebrow" style={{ color: '#fdba74' }}>Your level placement</span>
          <h1 style={{ fontSize: 32 }}>{LEVEL[result.level]}</h1>
          <p>{result.score} of {result.total} correct ({result.percent}%)</p>
        </section>
        <p className="muted" style={{ margin: 0 }}>{result.message}</p>
        <Link to={`/tracks/${slug}`} className="btn primary">See programs</Link>
      </div>
    )
  if (!test) return <p className="muted">Getting your questions…</p>

  const q = test.questions[index]
  const last = index === test.questions.length - 1
  const mm = left === null ? '' : `${String(Math.floor(left / 60)).padStart(2, '0')}:${String(left % 60).padStart(2, '0')}`
  return (
    <div className="stack">
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <div><strong>Skill test</strong><div className="small muted">Level placement, not a selection</div></div>
        <span className="chip gray" aria-label={`Time left ${mm}`}>{mm}</span>
      </div>
      <div className="row small muted" style={{ justifyContent: 'space-between' }}>
        <span>Question {index + 1} of {test.questions.length}</span>
        <span>{Math.round(((index + 1) / test.questions.length) * 100)}%</span>
      </div>
      <div className="progress" aria-hidden="true"><span style={{ width: `${((index + 1) / test.questions.length) * 100}%` }} /></div>
      <fieldset className="stack" style={{ border: 0, padding: 0, margin: 0 }}>
        <legend><h1 style={{ fontSize: 21, marginBottom: 8 }}>{q.text}</h1></legend>
        {q.options.map((opt, i) => (
          <label key={i} className={`option${answers[index] === i ? ' selected' : ''}`}>
            <input type="radio" name={`q${q.id}`} checked={answers[index] === i}
              onChange={() => setAnswers((a) => a.map((v, j) => (j === index ? i : v)))} />
            {opt}
          </label>
        ))}
      </fieldset>
      <div className="row">
        <button className="btn" style={{ flex: 1 }} disabled={index === 0} onClick={() => setIndex((i) => i - 1)}>Previous</button>
        {last ? (
          <button className="btn primary" style={{ flex: 2 }} onClick={submit}>See my level</button>
        ) : (
          <button className="btn primary" style={{ flex: 2 }} onClick={() => setIndex((i) => i + 1)}>Next question</button>
        )}
      </div>
      <p className="small muted" style={{ margin: 0 }}>Answers are checked on our server. You can skip a question.</p>
    </div>
  )
}
