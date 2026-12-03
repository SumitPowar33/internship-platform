import { useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import type { ModelViewerElement } from '../model-viewer'
import { useApi } from '../useApi'

export type Step = { title: string; text: string; position: string | null }
export type Concept = {
  slug: string; track_slug: string; track_title: string; week_no: number | null; title: string; summary: string
  minutes: number; model_url: string; steps: Step[]; supports_ar: boolean; supports_vr: boolean; is_published: boolean
}

export function ConceptList() {
  const { data, error } = useApi<Concept[]>('/concepts')
  return (
    <div className="stack">
      <div>
        <h1>Concept Lab</h1>
        <span className="muted small">See hard ideas in 3D, or place them on your table in AR</span>
      </div>
      {error && <p className="alert">{error.message}</p>}
      {data?.length === 0 && <p className="muted">New 3D lessons are coming soon.</p>}
      {data?.map((c, i) => (
        <Link key={c.slug} to={`/concepts/${c.slug}`} className="card stack" style={{ color: 'inherit', textDecoration: 'none', gap: 6, ...(i === 0 ? { border: '2px solid var(--accent)' } : {}) }}>
          <span className="small muted">{c.track_title}{c.week_no ? ` · week ${c.week_no}` : ''}</span>
          <strong style={{ fontSize: 17 }}>{c.title}</strong>
          <span className="small muted">{c.summary}</span>
          <div className="row" style={{ gap: 6 }}>
            <span className="chip gray">3D</span>
            {c.supports_ar && <span className="chip gray">AR</span>}
            {c.supports_vr && <span className="chip gray">VR</span>}
            <span className="small muted" style={{ marginLeft: 'auto' }}>{c.steps.length} steps · {c.minutes} min</span>
          </div>
        </Link>
      ))}
    </div>
  )
}

export function ConceptViewer() {
  const { slug = '' } = useParams()
  const { data: concept, error } = useApi<Concept>(`/concepts/${slug}`)
  const [step, setStep] = useState(0)
  const [canAR, setCanAR] = useState(false)
  const [ready, setReady] = useState(false)
  const viewer = useRef<ModelViewerElement | null>(null)

  useEffect(() => {
    let alive = true
    import('@google/model-viewer').then(() => alive && setReady(true)).catch(() => undefined)
    return () => { alive = false }
  }, [])

  useEffect(() => {
    const el = viewer.current
    if (!el) return
    const onLoad = () => setCanAR(Boolean(el.canActivateAR))
    el.addEventListener('load', onLoad)
    return () => el.removeEventListener('load', onLoad)
  }, [ready, concept])

  if (error) return <p className="alert">{error.status === 404 ? 'This lesson is not available.' : error.message}</p>
  if (!concept) return <p className="muted">Loading the 3D lesson…</p>
  const current = concept.steps[step]
  const last = concept.steps.length - 1

  return (
    <div className="stack concept">
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <div><h1 style={{ fontSize: 21 }}>{concept.title}</h1>
          <span className="small muted">{concept.track_title} · drag to turn, pinch to zoom</span></div>
        <Link to="/concepts" className="btn" style={{ minHeight: 40 }}>All lessons</Link>
      </div>

      <div className="stage">
        <model-viewer
          ref={viewer}
          src={concept.model_url}
          alt={`3D model: ${concept.title}`}
          camera-controls
          touch-action="pan-y"
          interaction-prompt="none"
          shadow-intensity="1"
          exposure="1.1"
          camera-orbit="0deg 72deg auto"
          ar={concept.supports_ar}
          ar-modes="webxr scene-viewer quick-look"
          ar-scale="auto"
          style={{ width: '100%', height: '100%', background: 'transparent' }}
        >
          {concept.steps.map((s, i) => s.position && (
            <button key={i} slot={`hotspot-${i}`} data-position={s.position} data-normal="0 0 1"
              className={`hotspot${i === step ? ' active' : ''}`} aria-label={`Step ${i + 1}: ${s.title}`} onClick={() => setStep(i)}>
              {i + 1}
            </button>
          ))}
          <span slot="ar-button" hidden />
          <span slot="progress-bar" hidden />
        </model-viewer>
        {!ready && <p className="stage-loading">Loading 3D…</p>}
      </div>

      <section className="card dark stack" style={{ gap: 8 }} aria-live="polite">
        <div className="row" style={{ justifyContent: 'space-between' }}>
          <span className="eyebrow" style={{ color: '#fdba74' }}>Step {step + 1} of {concept.steps.length}</span>
          <div className="row" style={{ gap: 4 }} aria-hidden="true">
            {concept.steps.map((_, i) => <span key={i} style={{ width: 18, height: 4, borderRadius: 2, background: i <= step ? 'var(--accent)' : 'var(--charcoal-2)' }} />)}
          </div>
        </div>
        <h2 style={{ fontSize: 18 }}>{current.title}</h2>
        <p style={{ margin: 0, color: '#d1d5db' }}>{current.text}</p>
        <div className="row">
          <button className="btn" style={{ flex: 1, background: 'transparent', color: '#fff', borderColor: 'var(--charcoal-2)' }}
            disabled={step === 0} onClick={() => setStep((s) => s - 1)}>Back</button>
          <button className="btn primary" style={{ flex: 2 }} disabled={step === last} onClick={() => setStep((s) => s + 1)}>Next step</button>
        </div>
      </section>

      <div className="grid2">
        {concept.supports_ar && (
          <button className="btn dark" onClick={() => viewer.current?.activateAR()} disabled={!canAR}
            title={canAR ? undefined : 'AR needs a phone with AR support (most recent Android phones and iPhones)'}>
            View in AR
          </button>
        )}
        <Link className="btn" to="/mentor">Ask the AI mentor</Link>
      </div>
      {concept.supports_ar && !canAR && ready && (
        <p className="small muted" style={{ margin: 0 }}>Open this page on a phone with AR (recent Android or iPhone) to place the model on your table.</p>
      )}

      <details className="card">
        <summary style={{ cursor: 'pointer' }}>All steps as text</summary>
        <ol style={{ margin: '8px 0 0', paddingLeft: 22 }}>
          {concept.steps.map((s, i) => <li key={i} style={{ marginBottom: 6 }}><strong>{s.title}.</strong> {s.text}</li>)}
        </ol>
      </details>
    </div>
  )
}
