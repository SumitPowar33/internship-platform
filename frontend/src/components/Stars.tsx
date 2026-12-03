import { useEffect, useState } from 'react'
import { api } from '../api'

type Rating = { kind: string; target_id: number; stars: number; comment: string }

/** The student's own ratings of one kind, keyed by item id. */
export function useMyRatings(kind: 'task' | 'resource', enabled = true) {
  const [map, setMap] = useState<Record<number, number>>({})
  useEffect(() => {
    if (!enabled) return
    const ctrl = new AbortController()
    api<Rating[]>(`/ratings/me?kind=${kind}`, { signal: ctrl.signal })
      .then((rows) => setMap(Object.fromEntries(rows.map((r) => [r.target_id, r.stars]))))
      .catch(() => {})
    return () => ctrl.abort()
  }, [kind, enabled])
  return [map, setMap] as const
}

/** 1–5 stars as a real radio group (works with keyboard and screen readers). */
export function Stars({ kind, id, value, label, onRated, compact = false }: {
  kind: 'task' | 'resource'; id: number; value?: number; label: string; onRated: (stars: number) => void; compact?: boolean
}) {
  const [busy, setBusy] = useState(false)
  const [failed, setFailed] = useState(false)
  const pick = async (stars: number) => {
    setBusy(true); setFailed(false)
    try {
      await api('/ratings', { method: 'PUT', body: { kind, target_id: id, stars, comment: '' } })
      onRated(stars)
    } catch {
      setFailed(true)
    } finally {
      setBusy(false)
    }
  }
  return (
    <fieldset className="stars" disabled={busy} style={{ border: 0, padding: 0, margin: 0 }}>
      <legend className={compact ? 'sr-only' : 'small muted'}>{label}</legend>
      <div className="row" style={{ gap: 2 }}>
        {[1, 2, 3, 4, 5].map((n) => (
          <label key={n} className="star" title={`${n} star${n > 1 ? 's' : ''}`}>
            <input type="radio" className="sr-only" name={`${kind}-${id}`} checked={value === n} onChange={() => pick(n)} />
            <svg width="26" height="26" viewBox="0 0 24 24" aria-hidden="true"
              fill={value && n <= value ? 'var(--accent)' : 'none'} stroke="var(--accent-text)" strokeWidth="1.6">
              <path d="M12 3l2.7 5.6 6.1.8-4.5 4.2 1.1 6.1L12 16.8 6.6 19.7l1.1-6.1L3.2 9.4l6.1-.8z" />
            </svg>
            <span className="sr-only">{n} star{n > 1 ? 's' : ''}</span>
          </label>
        ))}
      </div>
      {failed && <span className="small" role="alert">Could not save your rating.</span>}
    </fieldset>
  )
}
