import { NavLink, Outlet, Link } from 'react-router-dom'
import { useAuth } from '../auth'
import { Icon, Logo } from './Icon'
import { NotificationBell } from './NotificationBell'
import { ThemeToggle } from './ThemeToggle'

type NavItem = { to: string; label: string; icon: string }

function navFor(role: string | undefined): NavItem[] {
  if (role === 'admin')
    return [
      { to: '/admin', label: 'Admin', icon: 'grid' },
      { to: '/mentor/queue', label: 'Reviews', icon: 'queue' },
      { to: '/forum', label: 'Forum', icon: 'forum' },
      { to: '/tracks', label: 'Tracks', icon: 'book' },
      { to: '/quizzes', label: 'Quizzes', icon: 'trophy' },
    ]
  if (role === 'mentor')
    return [
      { to: '/mentor/queue', label: 'Reviews', icon: 'queue' },
      { to: '/mentor/students', label: 'Students', icon: 'grid' },
      { to: '/forum', label: 'Forum', icon: 'forum' },
      { to: '/live', label: 'Live', icon: 'video' },
      { to: '/squads', label: 'Squads', icon: 'grid' },
    ]
  if (role === 'student')
    return [
      { to: '/dashboard', label: 'Home', icon: 'home' },
      { to: '/resources', label: 'Resources', icon: 'book' },
      { to: '/concepts', label: 'Concept Lab', icon: 'cube' },
      { to: '/mentor', label: 'AI mentor', icon: 'chat' },
      { to: '/quizzes', label: 'Quizzes', icon: 'trophy' },
    ]
  return [
    { to: '/', label: 'Home', icon: 'home' },
    { to: '/tracks', label: 'Tracks', icon: 'book' },
    { to: '/concepts', label: '3D Lab', icon: 'cube' },
    { to: '/quizzes', label: 'Quizzes', icon: 'trophy' },
    { to: '/verify', label: 'Verify', icon: 'shield' },
  ]
}

export function Layout() {
  const { user, logout } = useAuth()
  const nav = navFor(user?.role)
  return (
    <div className="app">
      <a href="#main" className="sr-only">Skip to content</a>
      <header className="topbar">
        <Link to="/" className="brand"><Logo />InternForge</Link>
        <nav className="topnav" aria-label="Main">
          {nav.map((n) => <NavLink key={n.to} to={n.to} end={n.to === '/'}>{n.label}</NavLink>)}
        </nav>
        <div className="row">
          <ThemeToggle />
          {user ? (
            <>
              <NotificationBell />
              <Link to="/account" className="btn" style={{ minHeight: 44 }} aria-label="Your account">
                <Icon name="user" />
              </Link>
              <button className="btn" style={{ minHeight: 44 }} onClick={logout}>Sign out</button>
            </>
          ) : (
            <Link to="/login" className="btn" style={{ minHeight: 44 }}>Log in</Link>
          )}
        </div>
      </header>
      <main id="main" className="main">
        <Outlet />
      </main>
      <nav className="tabbar" aria-label="Main">
        {nav.map((n) => (
          <NavLink key={n.to} to={n.to} end={n.to === '/'}>
            <Icon name={n.icon} />
            {n.label}
          </NavLink>
        ))}
      </nav>
    </div>
  )
}
