import { useEffect, useState } from 'react';
import { Link, Outlet, useLocation } from 'react-router-dom';
import Sidebar from './Sidebar';
import { longDate } from '../lib/utils';
import { useStore } from '../lib/store';
import { useAuth } from '../lib/auth';

const TITLES: { match: (path: string) => boolean; label: string }[] = [
  { match: (p) => p === '/dashboard', label: 'Dashboard' },
  { match: (p) => p === '/subjects/new', label: 'Add subject' },
  { match: (p) => p.startsWith('/subjects/manage'), label: 'Subject Management' },
  { match: (p) => p.startsWith('/subjects'), label: 'My Subjects' },
  { match: (p) => p.startsWith('/materials'), label: 'My Study Materials' },
  { match: (p) => p.startsWith('/pyq'), label: 'PYQ Intelligence' },
  { match: (p) => p.startsWith('/questions'), label: 'Question Intelligence' },
  { match: (p) => p.startsWith('/workspace'), label: 'Study Workspace' },
  { match: (p) => p.startsWith('/exam'), label: 'Exam Rescue' },
  { match: (p) => p.startsWith('/revision'), label: 'Revision' },
  { match: (p) => p.startsWith('/progress'), label: 'Progress Intelligence' },
  { match: (p) => p.startsWith('/settings'), label: 'Settings' },
  { match: (p) => p.startsWith('/profile'), label: 'Profile' },
];

export default function Layout() {
  const [navOpen, setNavOpen] = useState(false);
  const location = useLocation();
  const { state, syncError, dismissSyncError } = useStore();
  const { user } = useAuth();
  const wide = location.pathname.startsWith('/workspace');
  const section = TITLES.find((entry) => entry.match(location.pathname))?.label ?? 'SEMAURA';

  useEffect(() => {
    setNavOpen(false);
    window.scrollTo({ top: 0 });
  }, [location.pathname]);

  return (
    <div className="shell">
      <Sidebar open={navOpen} onNavigate={() => setNavOpen(false)} />
      {navOpen && <button type="button" className="nav-scrim" aria-label="Close navigation" onClick={() => setNavOpen(false)} />}

      <div className={`main ${state.settings.readingWidth === 'wide' ? 'reading-wide' : ''}`}>
        <header className="topbar">
          <div className="topbar-left">
            <button type="button" className="menu-btn" onClick={() => setNavOpen((open) => !open)}>
              Menu
            </button>
            <span className="crumb">{section}</span>
          </div>
          <div className="topbar-right">
            <span className="topbar-date">{longDate()}</span>
            <Link to="/profile" className="topbar-avatar" aria-label="Open profile">
              {(user?.name || state.profile.name)
                .split(' ')
                .map((part) => part[0])
                .slice(0, 2)
                .join('')}
            </Link>
          </div>
        </header>

        {syncError ? (
          <div className="sync-banner" role="status">
            <span>{syncError}</span>
            <button type="button" className="text-btn" onClick={dismissSyncError}>
              Dismiss
            </button>
          </div>
        ) : null}

        <main className={`content ${wide ? 'wide' : ''}`}>
          <Outlet />
        </main>
      </div>
    </div>
  );
}
