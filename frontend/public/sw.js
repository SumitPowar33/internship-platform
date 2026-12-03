/* InternForge service worker: push notifications only (no offline caching, so the app is never stale). */
self.addEventListener('install', () => self.skipWaiting())
self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()))

self.addEventListener('push', (event) => {
  let data = { title: 'InternForge', body: '', link: '/' }
  try { data = { ...data, ...event.data.json() } } catch (e) { /* not JSON: show the default */ }
  const link = typeof data.link === 'string' && data.link.startsWith('/') ? data.link : '/'
  event.waitUntil(self.registration.showNotification(data.title, {
    body: data.body, icon: '/icon-192.png', badge: '/icon-192.png', data: { link },
  }))
})

self.addEventListener('notificationclick', (event) => {
  event.notification.close()
  const url = new URL(event.notification.data && event.notification.data.link || '/', self.location.origin).href
  event.waitUntil(self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then((wins) => {
    for (const w of wins) {
      if (w.url.startsWith(self.location.origin) && 'focus' in w) { w.navigate(url); return w.focus() }
    }
    return self.clients.openWindow(url)
  }))
})
