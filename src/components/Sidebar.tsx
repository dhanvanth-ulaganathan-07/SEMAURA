import { useMemo } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { useStore } from '../lib/store';
import { useAuth } from '../lib/auth';
import { initials, nextTopic, sortSubjectsByExam } from '../lib/utils';

const NAV = [
  { to: '/dashboard', label: 'Dashboard' },
  { to: '/subjects', label: 'My Subjects' },
  { to: '/subjects/manage', label: 'Subject Management' },
  { to: '/materials', label: 'Study Materials' },
  { to: '/pyq', label: 'PYQ Intelligence' },
  { to: '/questions', label: 'Question Intelligence' },
  { to: '/workspace', label: 'Study Workspace' },
  { to: '/exam', label: 'Exam Rescue' },
  { to: '/revision', label: 'Revision' },
  { to: '/progress', label: 'Progress Intelligence' },
];

export default function Sidebar({ open, onNavigate }: { open: boolean; onNavigate: () => void }) {
  const { state } = useStore();
  const { user, logout } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();

  const workspaceHref = useMemo(() => {
    const ordered = sortSubjectsByExam(state.subjects);
    const subject = ordered[0] ?? state.subjects[0];
    if (!subject) return '/workspace';
    const entry = nextTopic(subject);
    return entry ? `/workspace/${subject.id}/${entry.topic.id}` : '/workspace';
  }, [state.subjects]);

  const isActive = (to: string) => {
    if (to === '/subjects') {
      return (
        location.pathname.startsWith('/subjects') &&
        !location.pathname.startsWith('/subjects/manage')
      );
    }
    if (to === '/subjects/manage') return location.pathname.startsWith('/subjects/manage');
    if (to === '/materials') return location.pathname.startsWith('/materials');
    if (to === '/pyq') return location.pathname.startsWith('/pyq');
    if (to === '/questions') return location.pathname.startsWith('/questions');
    if (to === '/workspace') return location.pathname.startsWith('/workspace');
    return location.pathname === to;
  };

  return (
    <aside className={`sidebar ${open ? 'open' : ''}`} aria-label="Main navigation">
      <div className="sidebar-brand">
        <Link to="/dashboard" className="brand-name" onClick={onNavigate}>
          SEMAURA
        </Link>
        <p className="brand-tag">Your syllabus. Your AI. Your exam.</p>
      </div>

      <nav className="nav">
        {NAV.map((item, index) => (
          <Link
            key={item.to}
            to={item.to === '/workspace' ? workspaceHref : item.to}
            className={`nav-item ${isActive(item.to) ? 'active' : ''}`}
            onClick={onNavigate}
          >
            <span className="nav-index">{String(index + 1).padStart(2, '0')}</span>
            <span className="nav-label">{item.label}</span>
          </Link>
        ))}
      </nav>

      <div className="sidebar-foot">
        <Link to="/settings" className={`nav-item ${location.pathname === '/settings' ? 'active' : ''}`} onClick={onNavigate}>
          <span className="nav-index">
            {String(NAV.length + 1).padStart(2, '0')}
          </span>
          <span className="nav-label">Settings</span>
        </Link>
        <Link to="/profile" className={`profile-chip ${location.pathname === '/profile' ? 'active' : ''}`} onClick={onNavigate}>
          <span className="avatar">{initials(user?.name || state.profile.name)}</span>
          <span className="profile-chip-text">
            <span className="profile-chip-name">{user?.name || state.profile.name}</span>
            <span className="profile-chip-meta">Profile</span>
          </span>
        </Link>
        <button type="button" className="nav-item" onClick={async () => { await logout(); navigate('/login', { replace: true }); }}>
          <span className="nav-index">{String(NAV.length + 2).padStart(2, '0')}</span>
          <span className="nav-label">Logout</span>
        </button>
      </div>
    </aside>
  );
}
