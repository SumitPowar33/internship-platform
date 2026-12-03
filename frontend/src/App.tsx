import { Route, Routes } from 'react-router-dom'
import { RequireAuth } from './auth'
import { Layout } from './components/Layout'
import { Login, Register } from './pages/AuthPages'
import { Home, TrackPage, Tracks, Verify } from './pages/Public'
import { QuizList, QuizPage } from './pages/Quizzes'
import { SkillTest } from './pages/SkillTest'
import { Admin, MentorQueue } from './pages/Staff'
import { Certificates, Dashboard, Learn, MentorChat, Resources } from './pages/Student'

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route path="/" element={<Home />} />
        <Route path="/tracks" element={<Tracks />} />
        <Route path="/tracks/:slug" element={<TrackPage />} />
        <Route path="/verify" element={<Verify />} />
        <Route path="/verify/:code" element={<Verify />} />
        <Route path="/quizzes" element={<QuizList />} />
        <Route path="/quizzes/:quizId" element={<QuizPage />} />
        <Route path="/login" element={<Login />} />
        <Route path="/register" element={<Register />} />
        <Route path="/test/:slug" element={<RequireAuth><SkillTest /></RequireAuth>} />
        <Route path="/dashboard" element={<RequireAuth roles={['student']}><Dashboard /></RequireAuth>} />
        <Route path="/learn/:enrollmentId" element={<RequireAuth><Learn /></RequireAuth>} />
        <Route path="/resources" element={<RequireAuth roles={['student']}><Resources /></RequireAuth>} />
        <Route path="/mentor" element={<RequireAuth roles={['student']}><MentorChat /></RequireAuth>} />
        <Route path="/certificates" element={<RequireAuth roles={['student']}><Certificates /></RequireAuth>} />
        <Route path="/mentor/queue" element={<RequireAuth roles={['mentor', 'admin']}><MentorQueue /></RequireAuth>} />
        <Route path="/admin" element={<RequireAuth roles={['admin']}><Admin /></RequireAuth>} />
        <Route path="*" element={<p className="alert">Page not found.</p>} />
      </Route>
    </Routes>
  )
}
