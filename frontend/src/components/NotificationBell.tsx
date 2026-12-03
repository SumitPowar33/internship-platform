import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, streamEvents, type Notification } from '../api'
import { Icon } from './Icon'

type ListOut = { unread_count: number; items: Notification[] }

export function NotificationBell() {
  const [open, setOpen] = useState(false)
  const [items, setItems] = useState<Notification[]>([])
  const [unread, setUnread] = useState(0)
  const panelRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const ctrl = new AbortController()
    api<ListOut>('/notifications', { signal: ctrl.signal })
      .then((r) => {
        setItems(r.items)
        setUnread(r.unread_count)
      })
      .catch(() => undefined)

    // Live updates; reconnect after the server closes the stream (every 15 minutes) or on errors.
    let stopped = false
    const run = async () => {
      while (!stopped) {
        try {
          await streamEvents('/notifications/stream', (event, data) => {
            if (event !== 'notifications') return
            const d = data as { unread_count: number; new: Notification[] }
            setUnread(d.unread_count)
            if (d.new.length) setItems((prev) => [...d.new.slice().reverse(), ...prev].slice(0, 30))
          }, ctrl.signal)
        } catch {
          /* fall through to retry */
        }
        if (!stopped) await new Promise((r) => setTimeout(r, 5000))
      }
    }
    void run()
    return () => {
      stopped = true
      ctrl.abort()
    }
  }, [])

  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false)
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [open])

  const markAll = async () => {
    await api('/notifications/read-all', { method: 'POST' })
    setUnread(0)
    setItems((prev) => prev.map((n) => ({ ...n, is_read: true })))
  }

  const openOne = (n: Notification) => {
    setOpen(false)
    if (!n.is_read) {
      void api(`/notifications/${n.id}/read`, { method: 'POST' }).catch(() => undefined)
      setUnread((u) => Math.max(0, u - 1))
      setItems((prev) => prev.map((x) => (x.id === n.id ? { ...x, is_read: true } : x)))
    }
  }

  return (
    <div>
      <button className="iconbtn" aria-label={unread ? `Notifications, ${unread} unread` : 'Notifications'}
        aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        <Icon name="bell" />
        {unread > 0 && <span className="badge" aria-hidden="true">{unread > 99 ? '99+' : unread}</span>}
      </button>
      {open && (
        <div className="panel" ref={panelRef} role="dialog" aria-label="Notifications">
          <div className="row" style={{ justifyContent: 'space-between', padding: '4px 8px' }}>
            <strong>Notifications</strong>
            {unread > 0 && <button className="btn" style={{ minHeight: 36 }} onClick={markAll}>Mark all read</button>}
          </div>
          {items.length === 0 ? (
            <p className="muted small" style={{ padding: 8 }}>Nothing yet. We will tell you when a mentor reviews your work.</p>
          ) : (
            <ul>
              {items.map((n) => (
                <li key={n.id}>
                  <Link to={n.link || '/dashboard'} className={n.is_read ? '' : 'unread'} onClick={() => openOne(n)}>
                    <strong style={{ display: 'block' }}>{n.title}</strong>
                    {n.body && <span className="small muted">{n.body}</span>}
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  )
}
