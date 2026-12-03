import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api, ApiError } from '../api'

type Layer = { key: string; title: string; what: string; count: number; files: string[] }
type MapData = {
  submission_id: number; task_title: string; repo: string; commit_sha: string; files: number; stack: string[]
  layers: Layer[]; links: { from: string; to: string }[]; built_at: string
}

const COLOR: Record<string, string> = {
  ui: '#F97316', api: '#3B82F6', logic: '#8B5CF6', data: '#10B981', analysis: '#06B6D4', tests: '#EAB308', infra: '#64748B',
}

/** The student's own repo as stacked 3D layers (pages on top, data at the bottom). */
export function ProjectMapPage() {
  const { submissionId = '' } = useParams()
  const [data, setData] = useState<MapData | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(true)
  const [angle, setAngle] = useState(-35)
  const [flat, setFlat] = useState(false)
  const [picked, setPicked] = useState<string | null>(null)

  useEffect(() => {
    const ctrl = new AbortController()
    api<MapData>(`/submissions/${submissionId}/architecture`, { signal: ctrl.signal })
      .catch((e: unknown) => {
        if (e instanceof ApiError && e.status === 404) return api<MapData>(`/submissions/${submissionId}/architecture`, { method: 'POST', signal: ctrl.signal })
        throw e
      })
      .then((m) => { setData(m); setPicked(m.layers[0]?.key ?? null) })
      .catch((e: unknown) => { if ((e as Error).name !== 'AbortError') setError((e as Error).message) })
      .finally(() => setBusy(false))
    return () => ctrl.abort()
  }, [submissionId])

  if (busy) return <p className="muted">Reading your repository…</p>
  if (error) return <div className="stack"><p className="alert">{error}</p><Link to="/dashboard">Back to dashboard</Link></div>
  if (!data) return null
  const layers = data.layers
  const current = layers.find((l) => l.key === picked)
  const linked = new Set(data.links.filter((l) => l.from === picked || l.to === picked).flatMap((l) => [l.from, l.to]))

  return (
    <div className="stack">
      <h1>Your project in 3D</h1>
      <p className="muted small" style={{ margin: 0 }}>{data.task_title} · {data.repo} @{data.commit_sha.slice(0, 7)} · {data.files} files{data.stack.length ? ` · ${data.stack.join(', ')}` : ''}</p>
      <div className="stage" style={{ background: 'var(--card)', borderColor: 'var(--line)', perspective: 900, display: 'flex', alignItems: 'center', justifyContent: 'center', height: 360 }}>
        <div aria-hidden="true" style={{
          position: 'relative', width: 220, height: 150, transformStyle: 'preserve-3d',
          transform: flat ? 'none' : `rotateX(58deg) rotateZ(${angle}deg) translateZ(${-layers.length * 18}px)`,
        }}>
          {layers.map((l, i) => {
            const z = (layers.length - 1 - i) * 42
            const on = l.key === picked
            const near = linked.has(l.key)
            return (
              <div key={l.key} style={{
                position: 'absolute', inset: 0, borderRadius: 14, background: COLOR[l.key] ?? '#94A3B8',
                opacity: on ? 1 : near ? 0.8 : 0.45, border: on ? '3px solid var(--ink)' : '1px solid rgba(0,0,0,.25)',
                transform: flat ? `translateY(${(i - (layers.length - 1) / 2) * 44}px) scale(.9, .26)` : `translateZ(${z}px)`,
                boxShadow: '0 6px 18px rgba(0,0,0,.18)', display: 'flex', alignItems: 'center', justifyContent: 'center',
                color: '#111827', fontWeight: 700, fontSize: 14,
              }}>{flat ? '' : l.title}</div>
            )
          })}
        </div>
      </div>
      <div className="row" role="group" aria-label="View">
        <button className="btn" onClick={() => setAngle((a) => a - 30)} disabled={flat}>Turn left</button>
        <button className="btn" onClick={() => setAngle((a) => a + 30)} disabled={flat}>Turn right</button>
        <button className="btn" aria-pressed={flat} onClick={() => setFlat((f) => !f)}>{flat ? '3D view' : 'Flat view'}</button>
      </div>
      <div className="row" role="tablist" aria-label="Layers" style={{ gap: 6 }}>
        {layers.map((l) => (
          <button key={l.key} role="tab" aria-selected={l.key === picked} className={l.key === picked ? 'btn dark' : 'btn'}
            style={{ minHeight: 40, padding: '0 12px' }} onClick={() => setPicked(l.key)}>
            <span aria-hidden="true" style={{ width: 10, height: 10, borderRadius: 999, background: COLOR[l.key] }} />{l.title} ({l.count})
          </button>
        ))}
      </div>
      {current && (
        <section className="card stack" role="tabpanel" aria-label={current.title} style={{ gap: 6 }}>
          <strong>{current.title}</strong>
          <span className="small muted">{current.what}</span>
          <ul className="small" style={{ margin: 0, paddingLeft: 18 }}>
            {current.files.map((f) => <li key={f}><code>{f}</code></li>)}
            {current.count > current.files.length && <li className="muted">and {current.count - current.files.length} more</li>}
          </ul>
          {linked.size > 0 && (
            <span className="small">Talks to: {[...linked].filter((k) => k !== current.key).map((k) => layers.find((l) => l.key === k)?.title).join(', ')}</span>
          )}
        </section>
      )}
      <p className="small muted" style={{ margin: 0 }}>Built from your file and folder names only. Explain this picture in your viva or interview: it shows you know how your project fits together.</p>
    </div>
  )
}
