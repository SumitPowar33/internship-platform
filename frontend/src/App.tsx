import { Route, Routes } from 'react-router-dom'
import { RequireAuth } from './auth'
import { Layout } from './components/Layout'
import { ConceptList, ConceptViewer } from './pages/ConceptLab'
import { AdminContent, AdminEnrollments, AdminQuizzes, AdminUsers, StaffResources } from './pages/AdminPages'
import { Login, Register } from './pages/AuthPages'
import { Home, TrackPage, Tracks, Verify } from './pages/Public'
import { QuizList, QuizPage } from './pages/Quizzes'
import { SkillTest } from './pages/SkillTest'
import { Admin, MentorQueue } from './pages/Staff'
import { VivaPage } from './pages/Viva'
import { AchievementsPage } from './pages/Achievements'
import { PortfolioSettings, PublicPortfolio } from './pages/Portfolio'
import { AdminMentorStats, AdminRatings, MentorStudentDetail, MentorStudents } from './pages/MentorStudents'
import { Forum, ForumQuestion, LiveClasses } from './pages/Community'
import { SquadBoard, SquadList } from './pages/Squads'
import { ProjectMapPage } from './pages/ProjectMap'
import { Account } from './pages/Account'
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
        <Route path="/concepts" element={<ConceptList />} />
        <Route path="/concepts/:slug" element={<ConceptViewer />} />
        <Route path="/quizzes/:quizId" element={<QuizPage />} />
        <Route path="/login" element={<Login />} />
        <Route path="/register" element={<Register />} />
        <Route path="/test/:slug" element={<RequireAuth><SkillTest /></RequireAuth>} />
        <Route path="/dashboard" element={<RequireAuth roles={['student']}><Dashboard /></RequireAuth>} />
        <Route path="/learn/:enrollmentId" element={<RequireAuth><Learn /></RequireAuth>} />
        <Route path="/resources" element={<RequireAuth roles={['student']}><Resources /></RequireAuth>} />
        <Route path="/mentor" element={<RequireAuth roles={['student']}><MentorChat /></RequireAuth>} />
        <Route path="/certificates" element={<RequireAuth roles={['student']}><Certificates /></RequireAuth>} />
        <Route path="/p/:handle" element={<PublicPortfolio />} />
        <Route path="/portfolio" element={<RequireAuth roles={['student']}><PortfolioSettings /></RequireAuth>} />
        <Route path="/forum" element={<RequireAuth><Forum /></RequireAuth>} />
        <Route path="/forum/:questionId" element={<RequireAuth><ForumQuestion /></RequireAuth>} />
        <Route path="/account" element={<RequireAuth><Account /></RequireAuth>} />
        <Route path="/project-map/:submissionId" element={<RequireAuth><ProjectMapPage /></RequireAuth>} />
        <Route path="/squads" element={<RequireAuth><SquadList /></RequireAuth>} />
        <Route path="/squads/:squadId" element={<RequireAuth><SquadBoard /></RequireAuth>} />
        <Route path="/live" element={<RequireAuth><LiveClasses /></RequireAuth>} />
        <Route path="/achievements" element={<RequireAuth roles={['student']}><AchievementsPage /></RequireAuth>} />
        <Route path="/viva/:submissionId" element={<RequireAuth roles={['student']}><VivaPage /></RequireAuth>} />
        <Route path="/mentor/students" element={<RequireAuth roles={['mentor', 'admin']}><MentorStudents /></RequireAuth>} />
        <Route path="/mentor/students/:enrollmentId" element={<RequireAuth roles={['mentor', 'admin']}><MentorStudentDetail /></RequireAuth>} />
        <Route path="/admin/mentors" element={<RequireAuth roles={['admin']}><AdminMentorStats /></RequireAuth>} />
        <Route path="/admin/ratings" element={<RequireAuth roles={['admin']}><AdminRatings /></RequireAuth>} />
        <Route path="/mentor/queue" element={<RequireAuth roles={['mentor', 'admin']}><MentorQueue /></RequireAuth>} />
        <Route path="/admin" element={<RequireAuth roles={['admin']}><Admin /></RequireAuth>} />
        <Route path="/admin/enrollments" element={<RequireAuth roles={['admin']}><AdminEnrollments /></RequireAuth>} />
        <Route path="/admin/users" element={<RequireAuth roles={['admin']}><AdminUsers /></RequireAuth>} />
        <Route path="/admin/content" element={<RequireAuth roles={['admin']}><AdminContent /></RequireAuth>} />
        <Route path="/admin/quizzes" element={<RequireAuth roles={['admin']}><AdminQuizzes /></RequireAuth>} />
        <Route path="/staff/resources" element={<RequireAuth roles={['mentor', 'admin']}><StaffResources /></RequireAuth>} />
        <Route path="*" element={<p className="alert">Page not found.</p>} />
      </Route>
    </Routes>
  )
}
