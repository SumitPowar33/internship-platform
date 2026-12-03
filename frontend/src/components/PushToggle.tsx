import { useEffect, useState } from 'react'
import { api } from '../api'

type Config = { enabled: boolean; public_key: string | null }

function keyBytes(base64url: string) {
  const pad = '='.repeat((4 - (base64url.length % 4)) % 4)
  const raw = atob((base64url + pad).replace(/-/g, '+').replace(/_/g, '/'))
  return Uint8Array.from(raw, (c) => c.charCodeAt(0))
}

export function pushSupported() {
  return typeof window !== 'undefined' && 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window
}

/** "Get reminders on this phone": asks permission only when the student taps it. */
export function PushToggle() {
  const [config, setConfig] = useState<Config | null>(null)
  const [on, setOn] = useState(false)
  const [msg, setMsg] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (!pushSupported()) return
    api<Config>('/push/config').then(setConfig).catch(() => {})
    navigator.serviceWorker.getRegistration().then((reg) => reg?.pushManager.getSubscription()).then((sub) => setOn(!!sub)).catch(() => {})
  }, [])

  if (!config?.enabled || !config.public_key) return null

  const enable = async () => {
    setBusy(true); setMsg('')
    try {
      if ((await Notification.requestPermission()) !== 'granted') {
        setMsg('Notifications are blocked. You can allow them in your browser settings.')
        return
      }
      const reg = await navigator.serviceWorker.register('/sw.js')
      const sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(config.public_key!) })
      await api('/push/subscribe', { body: sub.toJSON() })
      setOn(true)
      setMsg('Done. You will get reminders on this device.')
    } catch {
      setMsg('Could not turn on notifications on this device.')
    } finally {
      setBusy(false)
    }
  }

  const disable = async () => {
    setBusy(true); setMsg('')
    try {
      const sub = await (await navigator.serviceWorker.getRegistration())?.pushManager.getSubscription()
      if (sub) {
        await api('/push/unsubscribe', { body: { endpoint: sub.endpoint } })
        await sub.unsubscribe()
      }
      setOn(false)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="card row" style={{ justifyContent: 'space-between' }}>
      <span className="small">{on ? 'Reminders are on for this device.' : 'Get feedback and class reminders on this phone.'}</span>
      <button className="btn" style={{ minHeight: 40 }} disabled={busy} onClick={on ? disable : enable}>{on ? 'Turn off' : 'Turn on'}</button>
      {msg && <p className="small" role="status" style={{ margin: 0, width: '100%' }}>{msg}</p>}
    </div>
  )
}
