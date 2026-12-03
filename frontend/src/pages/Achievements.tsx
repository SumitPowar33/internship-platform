import { Link } from 'react-router-dom'
import type { Enrollment } from '../api'
import { useApi } from '../useApi'
import { SkillBars } from './MentorStudents'

export type Achievements = {
  xp: number; level: number; level_xp: number; next_level_xp: number
  streak: number; longest_streak: number; active_today: boolean; last_7_days: boolean[]
  badges: { key: string; title: string; how: string; earned: boolean }[]
  recent: { at: string; xp: number; label: string }[]
}

const DAY = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']

function lastSevenLabels() {
  const today = new Date().getDay()
  return Array.from({ length: 7 }, (_, i) => DAY[(today - 6 + i + 7) % 7])
}

/** Compact card for the dashboard. */
export function AchievementsCard() {
  const { data } = useApi<Achievements>('/me/achievements')
  if (!data) return null
  const labels = lastSevenLabels()
  const earned = data.badges.filter((b) => b.earned).length
  return (
    <section className="card stack" style={{ gap: 10 }} aria-label="Your progress points">
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <div><span className="eyebrow">Level {data.level}</span><h2 style={{ fontSize: 18 }}>{data.xp} XP</h2></div>
        <div style={{ textAlign: 'right' }}>
          <strong style={{ fontSize: 18 }}>{data.streak}-day streak</strong>
          <div className="small muted">{data.active_today ? 'Studied today' : 'Study today to keep it'}</div>
        </div>
      </div>
      <div className="progress" role="progressbar" aria-label="XP to next level" aria-valuemin={0}
        aria-valuemax={data.next_level_xp} aria-valuenow={data.level_xp}>
        <span style={{ width: `${(data.level_xp / data.next_level_xp) * 100}%` }} />
      </div>
      <ol className="row" style={{ listStyle: 'none', margin: 0, padding: 0, justifyContent: 'space-between' }} aria-label="Last 7 days">
        {data.last_7_days.map((on, i) => (
          <li key={i} className="small" style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 4 }}>
            <span aria-hidden="true" style={{ width: 14, height: 14, borderRadius: 999, background: on ? '#F97316' : 'transparent', border: '2px solid #F97316' }} />
            <span className="muted">{labels[i]}<span className="sr-only">{on ? ': studied' : ': no study'}</span></span>
          </li>
        ))}
      </ol>
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <Link to="/achievements" className="small">{earned} of {data.badges.length} badges · see all</Link>
        <Link to="/portfolio" className="small">Public portfolio</Link>
      </div>
    </section>
  )
}

export function AchievementsPage() {
  const { data, error } = useApi<Achievements>('/me/achievements')
  if (error) return <p className="alert" role="alert">{error.message}</p>
  if (!data) return <p className="muted">Loading…</p>
  return (
    <div className="stack">
      <h1>Badges and XP</h1>
      <p className="muted small" style={{ margin: 0 }}>Points are just for motivation. They never affect your mentor's score and cannot be exchanged for anything.</p>
      <AchievementsCard />
      <p className="small" style={{ margin: 0 }}>Longest streak: {data.longest_streak} days</p>
      <MySkills />
      <h2 style={{ fontSize: 17 }}>Badges</h2>
      <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(150px, 1fr))', gap: 8 }}>
        {data.badges.map((b) => (
          <li key={b.key} className="card stack" style={{ gap: 4, opacity: b.earned ? 1 : 0.75, borderStyle: b.earned ? 'solid' : 'dashed' }}>
            <strong className="small">{b.title}</strong>
            <span className="small muted">{b.earned ? 'Earned' : b.how}</span>
          </li>
        ))}
      </ul>
      <h2 style={{ fontSize: 17 }}>Recent XP</h2>
      {data.recent.length === 0 ? <p className="muted small">Submit your first task to start earning XP.</p> : (
        <ul className="card" style={{ listStyle: 'none', margin: 0, padding: 0 }}>
          {data.recent.map((e, i) => (
            <li key={i} className="row" style={{ justifyContent: 'space-between', padding: '10px 14px', borderTop: i ? '1px solid var(--line, #E7E5E0)' : 0 }}>
              <span className="small">{e.label}</span><strong className="small">+{e.xp}</strong>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function MySkills() {
  const { data: enrollments } = useApi<Enrollment[]>('/enrollments/me')
  const active = enrollments?.find((e) => e.status === 'active' || e.status === 'completed')
  const { data } = useApi<{ skill: string; score: number | null; tasks: number; evidence: string[] }[]>(active ? `/me/skills/${active.id}` : null)
  if (!data) return null
  return (
    <section className="card stack" style={{ gap: 8 }} aria-label="Skills">
      <h2 style={{ fontSize: 17 }}>Skills from your reviewed work</h2>
      <SkillBars skills={data} />
    </section>
  )
}
