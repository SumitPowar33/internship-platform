import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api, ApiError, streamEvents, type LeaderRow, type Quiz } from '../api'
import { useAuth } from '../auth'
import { useApi } from '../useApi'

const STATE_CHIP: Record<string, string> = { open: 'chip ok', upcoming: 'chip gray', closed: 'chip gray' }

export function QuizList() {
  const { data, error } = useApi<Quiz[]>('/quizzes')
  return (
    <div className="stack">
      <h1>Free quizzes</h1>
      <p className="muted" style={{ margin: 0 }}>Always free to enter. One attempt each. Fastest correct answers top the leaderboard.</p>
      {error && <p className="alert">{error.message}</p>}
      {data?.length === 0 && <p className="muted">No quizzes right now. Check back soon.</p>}
      {data?.map((q) => (
        <Link key={q.id} to={`/quizzes/${q.id}`} className="card stack" style={{ color: 'inherit', textDecoration: 'none', gap: 6 }}>
          <div className="row" style={{ justifyContent: 'space-between' }}>
            <strong>{q.title}</strong><span className={STATE_CHIP[q.state]}>{q.state}</span>
          </div>
          {q.prize_text && <span className="small">{q.prize_text}</span>}
          <span className="small muted">{q.question_count} questions · Free entry</span>
        </Link>
      ))}
    </div>
  )
}

export function Leaderboard({ quizId }: { quizId: string }) {
  const { data: initial } = useApi<LeaderRow[]>(`/quizzes/${quizId}/leaderboard`)
  const [rows, setRows] = useState<LeaderRow[] | null>(null)
  const [live, setLive] = useState(false)

  useEffect(() => {
    const ctrl = new AbortController()
    streamEvents(`/quizzes/${quizId}/leaderboard/stream`, (event, data) => {
      if (event === 'leaderboard') {
        setRows(data as LeaderRow[])
        setLive(true)
      }
    }, ctrl.signal).catch(() => setLive(false))
    return () => ctrl.abort()
  }, [quizId])

  const shown = rows ?? initial ?? []
  return (
    <section className="card stack" style={{ gap: 8 }}>
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <h2 style={{ fontSize: 17 }}>Leaderboard</h2>
        {live && <span className="chip ok" aria-label="Updating live">Live</span>}
      </div>
      {shown.length === 0 ? <p className="muted small" style={{ margin: 0 }}>No one has played yet. Be the first!</p> : (
        <div className="tablewrap">
          <table>
            <thead><tr><th scope="col">#</th><th scope="col">Name</th><th scope="col">Score</th><th scope="col">Time</th></tr></thead>
            <tbody>
              {shown.map((r) => (
                <tr key={r.rank}><td>{r.rank}</td><td>{r.name}</td><td>{r.score}</td><td>{(r.time_taken_ms / 1000).toFixed(1)} s</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}

type Start = { quiz_id: number; start_token: string; questions: { id: number; text: string; options: string[] }[] }
type Result = { score: number; total: number; time_taken_ms: number; rank: number }

export function QuizPage() {
  const { quizId = '' } = useParams()
  const { user } = useAuth()
  const { data: quizzes } = useApi<Quiz[]>('/quizzes')
  const quiz = quizzes?.find((q) => String(q.id) === quizId)
  const [play, setPlay] = useState<Start | null>(null)
  const [answers, setAnswers] = useState<(number | null)[]>([])
  const [result, setResult] = useState<Result | null>(null)
  const [error, setError] = useState('')

  const begin = async () => {
    try {
      const s = await api<Start>(`/quizzes/${quizId}/start`, { method: 'POST' })
      setPlay(s)
      setAnswers(s.questions.map(() => null))
    } catch (e) {
      setError((e as ApiError).message)
    }
  }
  const submit = async () => {
    if (!play) return
    try {
      setResult(await api<Result>(`/quizzes/${quizId}/submit`, { body: { start_token: play.start_token, answers } }))
      setPlay(null)
    } catch (e) {
      setError((e as ApiError).message)
    }
  }

  return (
    <div className="stack">
      <h1>{quiz?.title ?? 'Quiz'}</h1>
      {quiz?.prize_text && <p style={{ margin: 0 }}>{quiz.prize_text}</p>}
      <span className="chip" style={{ alignSelf: 'flex-start' }}>Free entry · one attempt</span>
      {error && <p className="alert" role="alert">{error}</p>}
      {result && <p className="alert ok" role="status">You scored {result.score}/{result.total} in {(result.time_taken_ms / 1000).toFixed(1)} s. Your rank: #{result.rank}</p>}
      {!play && !result && quiz?.state === 'open' && (
        user ? <button className="btn primary" onClick={begin}>Start quiz</button> : <Link className="btn primary" to={`/login?next=/quizzes/${quizId}`}>Log in to play</Link>
      )}
      {play && (
        <div className="stack">
          {play.questions.map((q, qi) => (
            <fieldset key={q.id} className="card stack" style={{ gap: 8 }}>
              <legend className="sr-only">Question {qi + 1}</legend>
              <strong>{qi + 1}. {q.text}</strong>
              {q.options.map((o, oi) => (
                <label key={oi} className={`option${answers[qi] === oi ? ' selected' : ''}`}>
                  <input type="radio" name={`quiz-q${q.id}`} checked={answers[qi] === oi}
                    onChange={() => setAnswers((a) => a.map((v, j) => (j === qi ? oi : v)))} />{o}
                </label>
              ))}
            </fieldset>
          ))}
          <button className="btn primary" onClick={submit}>Submit answers</button>
        </div>
      )}
      <Leaderboard quizId={quizId} />
    </div>
  )
}
