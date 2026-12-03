import { useState, type FormEvent, type ReactNode } from 'react'
import { NavLink } from 'react-router-dom'
import { api, ApiError, inr, type Enrollment } from '../api'
import { useApi } from '../useApi'

// ---------------------------------------------------------------- shared bits

export function AdminNav() {
  const links: [string, string][] = [
    ['/admin', 'Overview'], ['/admin/enrollments', 'Enrolments'], ['/admin/users', 'Users'],
    ['/admin/content', 'Content'], ['/admin/quizzes', 'Quizzes'], ['/staff/resources', 'Resources'], ['/admin/ratings', 'Ratings'], ['/admin/mentors', 'Mentor fairness'],
  ]
  return (
    <nav aria-label="Admin" className="row" style={{ gap: 6 }}>
      {links.map(([to, label]) => (
        <NavLink key={to} to={to} end className={({ isActive }) => (isActive ? 'btn dark' : 'btn')} style={{ minHeight: 40, padding: '0 12px' }}>
          {label}
        </NavLink>
      ))}
    </nav>
  )
}

function useAction() {
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)
  const [busy, setBusy] = useState(false)
  const run = async (fn: () => Promise<unknown>, okText: string) => {
    setBusy(true)
    setMsg(null)
    try {
      await fn()
      setMsg({ ok: true, text: okText })
      return true
    } catch (e) {
      setMsg({ ok: false, text: (e as ApiError).message })
      return false
    } finally {
      setBusy(false)
    }
  }
  const banner: ReactNode = msg && <p className={msg.ok ? 'alert ok' : 'alert'} role="status">{msg.text}</p>
  return { run, busy, banner }
}

type AdminUser = { id: number; name: string; email: string; role: string; is_active: boolean }

// ---------------------------------------------------------------- enrolments

export function AdminEnrollments() {
  const [status, setStatus] = useState('pending_payment')
  const { data, reload } = useApi<Enrollment[]>(`/admin/enrollments?status=${status}`)
  const { data: mentors } = useApi<AdminUser[]>('/admin/users?role=mentor')
  const { run, busy, banner } = useAction()
  const act = async (fn: () => Promise<unknown>, ok: string) => (await run(fn, ok)) && reload()

  return (
    <div className="stack">
      <AdminNav />
      <h1>Enrolments</h1>
      <div className="field" style={{ maxWidth: 260 }}>
        <label htmlFor="estatus">Show</label>
        <select id="estatus" value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="pending_payment">Waiting for payment</option>
          <option value="active">Active</option>
          <option value="completed">Completed</option>
          <option value="cancelled">Cancelled</option>
        </select>
      </div>
      {banner}
      {data?.length === 0 && <p className="muted">Nothing here.</p>}
      {data?.map((e) => (
        <div key={e.id} className="card stack" style={{ gap: 8 }}>
          <div className="row" style={{ justifyContent: 'space-between' }}>
            <strong>#{e.id} · {e.track_title} · {e.months} months</strong>
            <span className="chip gray">{inr(e.price_inr)}</span>
          </div>
          <span className="small muted">Mentor: {e.mentor_name ?? 'not assigned'}{e.start_date ? ` · started ${e.start_date}` : ''}</span>
          <div className="row">
            {e.status === 'pending_payment' && (
              <button className="btn primary" disabled={busy}
                onClick={() => act(() => api(`/admin/enrollments/${e.id}/activate`, { body: {} }), 'Payment confirmed and program started.')}>
                Confirm payment
              </button>
            )}
            {(e.status === 'active' || e.status === 'pending_payment') && (
              <>
                <label className="sr-only" htmlFor={`m-${e.id}`}>Assign mentor for enrolment {e.id}</label>
                <select id={`m-${e.id}`} defaultValue="" style={{ width: 'auto' }}
                  onChange={(ev) => ev.target.value && act(() => api(`/admin/enrollments/${e.id}/assign-mentor`, { body: { mentor_id: Number(ev.target.value) } }), 'Mentor assigned.')}>
                  <option value="">Assign mentor…</option>
                  {mentors?.filter((m) => m.is_active).map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
                </select>
                <button className="btn" disabled={busy}
                  onClick={() => act(() => api(`/admin/enrollments/${e.id}/cancel`, { method: 'POST' }), 'Enrolment cancelled.')}>
                  Cancel
                </button>
              </>
            )}
          </div>
        </div>
      ))}
    </div>
  )
}

// ---------------------------------------------------------------- users

export function AdminUsers() {
  const [role, setRole] = useState('')
  const [q, setQ] = useState('')
  const params = new URLSearchParams({ ...(role && { role }), ...(q && { q }) }).toString()
  const { data, reload } = useApi<AdminUser[]>(`/admin/users${params ? `?${params}` : ''}`)
  const { run, busy, banner } = useAction()
  const [form, setForm] = useState({ name: '', email: '', role: 'mentor', password: '' })

  const create = async (e: FormEvent) => {
    e.preventDefault()
    if (await run(() => api('/admin/users', { body: form }), `${form.role === 'mentor' ? 'Mentor' : 'Admin'} account created.`)) {
      setForm({ name: '', email: '', role: 'mentor', password: '' })
      reload()
    }
  }
  const toggle = async (u: AdminUser) =>
    (await run(() => api(`/admin/users/${u.id}`, { method: 'PATCH', body: { is_active: !u.is_active } }),
      u.is_active ? 'Account disabled.' : 'Account enabled.')) && reload()

  return (
    <div className="stack">
      <AdminNav />
      <h1>Users</h1>
      {banner}
      <form className="card stack" onSubmit={create}>
        <strong>Add a mentor or admin</strong>
        <span className="small muted">Students sign up themselves (age and guardian rules apply).</span>
        <div className="grid2">
          <div className="field"><label htmlFor="uname">Name</label><input id="uname" required minLength={2} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></div>
          <div className="field"><label htmlFor="uemail">Email</label><input id="uemail" type="email" required value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></div>
          <div className="field"><label htmlFor="urole">Role</label>
            <select id="urole" value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}><option value="mentor">Mentor</option><option value="admin">Admin</option></select></div>
          <div className="field"><label htmlFor="upw">Temporary password</label><input id="upw" type="password" required minLength={10} autoComplete="new-password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} /></div>
        </div>
        <button className="btn primary" disabled={busy}>Create account</button>
      </form>
      <div className="row">
        <div className="field" style={{ flex: 1, minWidth: 180 }}><label htmlFor="usearch">Search</label><input id="usearch" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Name or email" /></div>
        <div className="field"><label htmlFor="ufilter">Role</label>
          <select id="ufilter" value={role} onChange={(e) => setRole(e.target.value)} style={{ width: 'auto' }}>
            <option value="">All</option><option value="student">Students</option><option value="mentor">Mentors</option><option value="admin">Admins</option>
          </select></div>
      </div>
      <div className="card tablewrap" style={{ padding: 8 }}>
        <table>
          <thead><tr><th scope="col">Name</th><th scope="col">Email</th><th scope="col">Role</th><th scope="col">Status</th><th scope="col"><span className="sr-only">Action</span></th></tr></thead>
          <tbody>
            {data?.map((u) => (
              <tr key={u.id}>
                <td>{u.name}</td><td>{u.email}</td><td>{u.role}</td>
                <td><span className={u.is_active ? 'chip ok' : 'chip gray'}>{u.is_active ? 'Active' : 'Disabled'}</span></td>
                <td><button className="btn" style={{ minHeight: 36 }} disabled={busy} onClick={() => toggle(u)}>{u.is_active ? 'Disable' : 'Enable'}</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------- content

type AdminTrack = { id: number; slug: string; title: string; summary: string; is_active: boolean }
type AdminProgram = { id: number; months: number; price_inr: number; total_weeks: number }
type AdminTask = { id: number; week_no: number; title: string; brief: string; deliverables: string }
type AdminQuestion = { id: number; text: string; options: string[]; correct_index: number; difficulty: number; status: string }

function TaskEditor({ task, onSaved }: { task: AdminTask; onSaved: () => void }) {
  const [title, setTitle] = useState(task.title)
  const [brief, setBrief] = useState(task.brief)
  const { run, busy, banner } = useAction()
  const changed = title !== task.title || brief !== task.brief
  return (
    <details className="card">
      <summary style={{ cursor: 'pointer', minHeight: 32 }}><strong>Week {task.week_no}:</strong> {task.title}</summary>
      <div className="stack" style={{ marginTop: 10 }}>
        {banner}
        <div className="field"><label htmlFor={`tt-${task.id}`}>Title</label><input id={`tt-${task.id}`} value={title} onChange={(e) => setTitle(e.target.value)} /></div>
        <div className="field"><label htmlFor={`tb-${task.id}`}>Brief</label><textarea id={`tb-${task.id}`} value={brief} onChange={(e) => setBrief(e.target.value)} /></div>
        <button className="btn primary" disabled={!changed || busy}
          onClick={async () => (await run(() => api(`/admin/tasks/${task.id}`, { method: 'PATCH', body: { title, brief } }), 'Saved.')) && onSaved()}>
          Save week {task.week_no}
        </button>
      </div>
    </details>
  )
}

export function AdminContent() {
  const { data: tracks, reload: reloadTracks } = useApi<AdminTrack[]>('/admin/tracks')
  const [slug, setSlug] = useState('')
  const track = tracks?.find((t) => t.slug === slug) ?? tracks?.[0]
  const { data: detail } = useApi<{ programs: AdminProgram[] }>(track ? `/tracks/${track.slug}` : null)
  const [programId, setProgramId] = useState<number | null>(null)
  const program = detail?.programs.find((p) => p.id === programId) ?? detail?.programs.at(-1)
  const { data: tasks, reload: reloadTasks } = useApi<AdminTask[]>(program ? `/admin/programs/${program.id}/tasks` : null)
  const { data: drafts, reload: reloadDrafts } = useApi<AdminQuestion[]>(track ? `/admin/tracks/${track.slug}/questions?status=draft` : null)
  const { run, busy, banner } = useAction()
  const [notes, setNotes] = useState({ title: '', text: '' })

  const togglePublished = async () =>
    track && (await run(() => api(`/admin/tracks/${track.slug}`, { method: 'PATCH', body: { is_active: !track.is_active } }),
      track.is_active ? 'Track hidden.' : 'Track published.')) && reloadTracks()
  const generate = async () =>
    track && (await run(() => api(`/admin/ai/generate-questions`, { body: { track_slug: track.slug, count: 5 } }),
      'AI wrote 5 draft questions. Check and approve the good ones.')) && reloadDrafts()
  const approve = async (id: number) => (await run(() => api(`/admin/questions/${id}/approve`, { method: 'POST' }), 'Question approved.')) && reloadDrafts()
  const upload = async (e: FormEvent) => {
    e.preventDefault()
    if (track && (await run(() => api('/admin/knowledge', { body: { track_slug: track.slug, ...notes } }), 'Notes added. The AI mentor can use them now.')))
      setNotes({ title: '', text: '' })
  }

  return (
    <div className="stack">
      <AdminNav />
      <h1>Content</h1>
      {banner}
      <div className="row">
        <div className="field" style={{ flex: 1, minWidth: 200 }}><label htmlFor="ctrack">Track</label>
          <select id="ctrack" value={track?.slug ?? ''} onChange={(e) => { setSlug(e.target.value); setProgramId(null) }}>
            {tracks?.map((t) => <option key={t.slug} value={t.slug}>{t.title}{t.is_active ? '' : ' (hidden)'}</option>)}
          </select></div>
        {track && <button className="btn" onClick={togglePublished} disabled={busy}>{track.is_active ? 'Hide track' : 'Publish track'}</button>}
      </div>

      <section className="stack">
        <div className="row" style={{ justifyContent: 'space-between' }}>
          <h2 style={{ fontSize: 18 }}>Weekly tasks</h2>
          {detail && (
            <select aria-label="Program" value={program?.id ?? ''} onChange={(e) => setProgramId(Number(e.target.value))} style={{ width: 'auto' }}>
              {detail.programs.map((p) => <option key={p.id} value={p.id}>{p.months} months · {inr(p.price_inr)}</option>)}
            </select>
          )}
        </div>
        {tasks?.map((t) => <TaskEditor key={t.id} task={t} onSaved={reloadTasks} />)}
      </section>

      <section className="stack">
        <div className="row" style={{ justifyContent: 'space-between' }}>
          <h2 style={{ fontSize: 18 }}>Skill test questions waiting for approval</h2>
          <button className="btn" onClick={generate} disabled={busy}>Write 5 drafts with AI</button>
        </div>
        {drafts?.length === 0 && <p className="muted small">No drafts waiting.</p>}
        {drafts?.map((q) => (
          <div key={q.id} className="card stack" style={{ gap: 6 }}>
            <strong>{q.text}</strong>
            <ol style={{ margin: 0, paddingLeft: 22 }}>
              {q.options.map((o, i) => <li key={i} style={i === q.correct_index ? { fontWeight: 700, color: 'var(--ok)' } : undefined}>{o}{i === q.correct_index ? ' ✓ correct' : ''}</li>)}
            </ol>
            <button className="btn primary" style={{ alignSelf: 'flex-start' }} onClick={() => approve(q.id)} disabled={busy}>Approve</button>
          </div>
        ))}
      </section>

      <form className="card stack" onSubmit={upload}>
        <h2 style={{ fontSize: 18 }}>Add course notes for the AI mentor</h2>
        <div className="field"><label htmlFor="ntitle">Title</label><input id="ntitle" required minLength={3} value={notes.title} onChange={(e) => setNotes({ ...notes, title: e.target.value })} placeholder="Week 5 · Files & CSV" /></div>
        <div className="field"><label htmlFor="ntext">Notes (plain text or Markdown)</label><textarea id="ntext" required rows={8} value={notes.text} onChange={(e) => setNotes({ ...notes, text: e.target.value })} /></div>
        <button className="btn primary" disabled={busy}>Add notes</button>
      </form>
    </div>
  )
}

// ---------------------------------------------------------------- quizzes

type AdminQuiz = { id: number; title: string; prize_text: string; starts_at: string; ends_at: string; is_published: boolean; question_count: number; attempts: number }
type DraftQ = { text: string; options: string[]; correct_index: number }
const emptyQ = (): DraftQ => ({ text: '', options: ['', '', '', ''], correct_index: 0 })

function toIso(local: string): string {
  return new Date(local).toISOString() // browser local time -> UTC with zone
}

export function AdminQuizzes() {
  const { data, reload } = useApi<AdminQuiz[]>('/admin/quizzes')
  const { run, busy, banner } = useAction()
  const [meta, setMeta] = useState({ title: '', prize_text: '', starts_at: '', ends_at: '' })
  const [questions, setQuestions] = useState<DraftQ[]>([emptyQ()])
  const setQ = (i: number, q: Partial<DraftQ>) => setQuestions((qs) => qs.map((x, j) => (j === i ? { ...x, ...q } : x)))

  const create = async (e: FormEvent) => {
    e.preventDefault()
    const body = { ...meta, starts_at: toIso(meta.starts_at), ends_at: toIso(meta.ends_at), questions }
    if (await run(() => api('/admin/quizzes', { body }), 'Quiz saved as a draft. Publish it when ready.')) {
      setMeta({ title: '', prize_text: '', starts_at: '', ends_at: '' })
      setQuestions([emptyQ()])
      reload()
    }
  }
  const publish = async (q: AdminQuiz) =>
    (await run(() => api(`/admin/quizzes/${q.id}`, { method: 'PATCH', body: { is_published: !q.is_published } }),
      q.is_published ? 'Quiz hidden.' : 'Quiz published. Students have been notified.')) && reload()

  return (
    <div className="stack">
      <AdminNav />
      <h1>Quizzes</h1>
      <p className="small muted" style={{ margin: 0 }}>Quizzes are always free to enter (Online Gaming Act 2025). There is no fee field on purpose.</p>
      {banner}
      {data?.map((q) => (
        <div key={q.id} className="card row" style={{ justifyContent: 'space-between' }}>
          <span><strong>{q.title}</strong><br /><span className="small muted">{q.question_count} questions · {q.attempts} played · ends {new Date(q.ends_at).toLocaleString('en-IN')}</span></span>
          <button className={q.is_published ? 'btn' : 'btn primary'} onClick={() => publish(q)} disabled={busy}>{q.is_published ? 'Unpublish' : 'Publish'}</button>
        </div>
      ))}
      <form className="card stack" onSubmit={create}>
        <h2 style={{ fontSize: 18 }}>New quiz</h2>
        <div className="field"><label htmlFor="qtitle">Title</label><input id="qtitle" required minLength={3} value={meta.title} onChange={(e) => setMeta({ ...meta, title: e.target.value })} /></div>
        <div className="field"><label htmlFor="qprize">Prize text</label><input id="qprize" value={meta.prize_text} onChange={(e) => setMeta({ ...meta, prize_text: e.target.value })} placeholder="Top 3 win a free 3-month program" /></div>
        <div className="grid2">
          <div className="field"><label htmlFor="qstart">Starts</label><input id="qstart" type="datetime-local" required value={meta.starts_at} onChange={(e) => setMeta({ ...meta, starts_at: e.target.value })} /></div>
          <div className="field"><label htmlFor="qend">Ends</label><input id="qend" type="datetime-local" required value={meta.ends_at} onChange={(e) => setMeta({ ...meta, ends_at: e.target.value })} /></div>
        </div>
        {questions.map((q, i) => (
          <fieldset key={i} className="card stack" style={{ gap: 8 }}>
            <legend className="small" style={{ fontWeight: 600 }}>Question {i + 1}</legend>
            <div className="field"><label htmlFor={`qt-${i}`}>Question</label><input id={`qt-${i}`} required minLength={10} value={q.text} onChange={(e) => setQ(i, { text: e.target.value })} /></div>
            {q.options.map((o, oi) => (
              <div key={oi} className="row" style={{ flexWrap: 'nowrap' }}>
                <input type="radio" name={`correct-${i}`} aria-label={`Option ${oi + 1} is correct`} checked={q.correct_index === oi} onChange={() => setQ(i, { correct_index: oi })} style={{ width: 20, minHeight: 0 }} />
                <label className="sr-only" htmlFor={`qo-${i}-${oi}`}>Option {oi + 1}</label>
                <input id={`qo-${i}-${oi}`} required value={o} placeholder={`Option ${oi + 1}`} onChange={(e) => setQ(i, { options: q.options.map((x, j) => (j === oi ? e.target.value : x)) })} />
              </div>
            ))}
          </fieldset>
        ))}
        <div className="row">
          <button type="button" className="btn" onClick={() => setQuestions((qs) => [...qs, emptyQ()])}>Add question</button>
          <button className="btn primary" disabled={busy}>Save quiz</button>
        </div>
      </form>
    </div>
  )
}

// ---------------------------------------------------------------- resources (mentors and admins)

type ResourceRow = { id: number; week_no: number | null; kind: string; title: string; url: string }

export function StaffResources() {
  const { data: tracks } = useApi<AdminTrack[] | { slug: string; title: string }[]>('/tracks')
  const [slug, setSlug] = useState('')
  const track = slug || tracks?.[0]?.slug || ''
  const { data, reload } = useApi<{ items: ResourceRow[] }>(track ? `/resources?track_slug=${track}` : null)
  const { run, busy, banner } = useAction()
  const [form, setForm] = useState({ kind: 'video', title: '', url: '', week_no: '', description: '' })

  const add = async (e: FormEvent) => {
    e.preventDefault()
    const body = { track_slug: track, kind: form.kind, title: form.title, url: form.url, description: form.description,
      week_no: form.week_no ? Number(form.week_no) : null }
    if (await run(() => api('/resources', { body }), 'Resource added. Students and the AI mentor can use it now.')) {
      setForm({ kind: 'video', title: '', url: '', week_no: '', description: '' })
      reload()
    }
  }
  const remove = async (id: number) => (await run(() => api(`/resources/${id}`, { method: 'DELETE' }), 'Resource removed.')) && reload()

  return (
    <div className="stack">
      <h1>Resources</h1>
      {banner}
      <div className="field"><label htmlFor="rtrack">Track</label>
        <select id="rtrack" value={track} onChange={(e) => setSlug(e.target.value)}>
          {tracks?.map((t) => <option key={t.slug} value={t.slug}>{t.title}</option>)}
        </select></div>
      <form className="card stack" onSubmit={add}>
        <strong>Add a link</strong>
        <div className="grid2">
          <div className="field"><label htmlFor="rkind">Type</label>
            <select id="rkind" value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })}>
              <option value="video">Video</option><option value="cheat_sheet">Cheat sheet</option><option value="pdf">PDF</option>
              <option value="practice">Practice</option><option value="link">Link</option>
            </select></div>
          <div className="field"><label htmlFor="rweek">Week (empty = whole track)</label><input id="rweek" type="number" min={1} max={52} value={form.week_no} onChange={(e) => setForm({ ...form, week_no: e.target.value })} /></div>
        </div>
        <div className="field"><label htmlFor="rtitle">Title</label><input id="rtitle" required minLength={3} value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} /></div>
        <div className="field"><label htmlFor="rurl">Link (https only)</label><input id="rurl" type="url" required value={form.url} onChange={(e) => setForm({ ...form, url: e.target.value })} /></div>
        <div className="field"><label htmlFor="rdesc">Short description</label><textarea id="rdesc" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></div>
        <button className="btn primary" disabled={busy}>Add resource</button>
      </form>
      {data?.items.map((r) => (
        <div key={r.id} className="card row" style={{ justifyContent: 'space-between' }}>
          <span><a href={r.url} target="_blank" rel="noopener noreferrer">{r.title}</a><br /><span className="small muted">{r.kind}{r.week_no ? ` · week ${r.week_no}` : ''}</span></span>
          <button className="btn" onClick={() => remove(r.id)} disabled={busy}>Remove</button>
        </div>
      ))}
    </div>
  )
}
