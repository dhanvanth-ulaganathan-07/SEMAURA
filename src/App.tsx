import { Navigate, Route, Routes } from 'react-router-dom';
import { useAuth } from './lib/auth';
import Layout from './components/Layout';
import Dashboard from './pages/Dashboard';
import Subjects from './pages/Subjects';
import StudyMaterials from './pages/StudyMaterials';
import PYQIntelligence from './pages/PYQIntelligence';
import QuestionIntelligence from './pages/QuestionIntelligence';
import ProgressIntelligence from './pages/ProgressIntelligence';
import SubjectManagement from './pages/SubjectManagement';
import AddSubject from './pages/AddSubject';
import Syllabus from './pages/Syllabus';
import Workspace from './pages/Workspace';
import ExamRescue from './pages/ExamRescue';
import Revision from './pages/Revision';
import Settings from './pages/Settings';
import Profile from './pages/Profile';
import Login from './pages/Login';
import SignUp from './pages/SignUp';
import Admin from './pages/Admin';

function Protected({ children }: { children: React.ReactNode }) {
  const { user, loading } = useAuth();
  if (loading) return null;
  if (!user) return <Navigate to="/login" replace />;
  return <>{children}</>;
}

function GuestOnly({ children }: { children: React.ReactNode }) {
  const { user, loading } = useAuth();
  if (loading) return null;
  if (user) return <Navigate to={user.role === 'admin' ? '/admin' : '/dashboard'} replace />;
  return <>{children}</>;
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<GuestOnly><Login /></GuestOnly>} />
      <Route path="/signup" element={<GuestOnly><SignUp /></GuestOnly>} />
      <Route path="/admin" element={<Protected><Admin /></Protected>} />

      <Route path="/" element={<Protected><Layout /></Protected>}>
        <Route index element={<Navigate to="/dashboard" replace />} />
        <Route path="dashboard" element={<Dashboard />} />
        <Route path="subjects" element={<Subjects />} />
        <Route path="subjects/new" element={<AddSubject />} />
        <Route path="subjects/manage" element={<SubjectManagement />} />
        <Route path="subjects/:subjectId" element={<Syllabus />} />
        <Route path="materials" element={<StudyMaterials />} />
        <Route path="pyq" element={<PYQIntelligence />} />
        <Route path="questions" element={<QuestionIntelligence />} />
        <Route path="workspace" element={<Workspace />} />
        <Route path="workspace/:subjectId" element={<Workspace />} />
        <Route path="workspace/:subjectId/:topicId" element={<Workspace />} />
        <Route path="exam" element={<ExamRescue />} />
        <Route path="revision" element={<Revision />} />
        <Route path="progress" element={<ProgressIntelligence />} />
        <Route path="settings" element={<Settings />} />
        <Route path="profile" element={<Profile />} />
        <Route path="*" element={<Navigate to="/dashboard" replace />} />
      </Route>
    </Routes>
  );
}