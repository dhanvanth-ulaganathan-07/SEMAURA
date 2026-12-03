import { Link } from 'react-router-dom';
import { Bar, SectionTitle } from '../components/UI';
import { useStore } from '../lib/store';
import { useAuth } from '../lib/auth';
import {
  allTopics,
  formatDate,
  initials,
  overallProgress,
  plural,
  subjectCounts,
  subjectProgress,
} from '../lib/utils';

export default function Profile() {
  const { state } = useStore();
  const { user } = useAuth();
  const profileName = user?.name || state.profile.name;
  const profileSemester = user?.semester
    ? (String(user.semester).toLowerCase().startsWith('semester')
        ? String(user.semester)
        : `Semester ${user.semester}`)
    : state.profile.semester;
  const topics = state.subjects.flatMap((subject) => allTopics(subject));
  const completed = topics.filter((entry) => entry.topic.status === 'completed').length;
  const revised = state.revision.filter((item) => item.revised).length;
  const practiceScore = state.quiz.reduce((sum, entry) => sum + entry.score, 0);
  const practiceTotal = state.quiz.reduce((sum, entry) => sum + entry.total, 0);
  const practicePercent = practiceTotal ? Math.round((practiceScore / practiceTotal) * 100) : 0;

  return (
    <div className="page">
      <header className="profile-hero panel">
        <span className="profile-avatar">{initials(profileName || '?')}</span>
        <div className="profile-identity">
          <p className="eyebrow">Student profile</p>
          <h1 className="display">{profileName || 'Not provided'}</h1>
          <p className="page-sub">
            {(state.profile.programme || 'Not provided')} · {profileSemester || 'Not provided'}
          </p>
        </div>
        <div className="profile-hero-side">
          <div>
            <p className="label">Total completion</p>
            <p className="profile-percent">{overallProgress(state.subjects)}%</p>
          </div>
          <Link className="btn ghost" to="/settings">
            Edit details
          </Link>
        </div>
      </header>

      <section className="overview-grid">
        <div className="panel stat-card">
          <p className="label">Subjects</p>
          <p className="stat-value">{String(state.subjects.length).padStart(2, '0')}</p>
          <p className="stat-note">Across {plural(new Set(state.subjects.map((item) => item.semester)).size, 'semester')}</p>
        </div>
        <div className="panel stat-card">
          <p className="label">Topics completed</p>
          <p className="stat-value">
            {completed}
            <span className="stat-frac">/ {topics.length}</span>
          </p>
          <p className="stat-note">Every unit mapped from your syllabi</p>
        </div>
        <div className="panel stat-card">
          <p className="label">Revision sheets revised</p>
          <p className="stat-value">
            {revised}
            <span className="stat-frac">/ {state.revision.length}</span>
          </p>
          <p className="stat-note">Final-pass material marked done</p>
        </div>
        <div className="panel stat-card accent-card">
          <p className="label">Recall accuracy</p>
          <p className="stat-value">{practicePercent}%</p>
          <p className="stat-note">
            {practiceScore} of {practiceTotal} prompts recalled
          </p>
        </div>
      </section>

      <section className="panel panel-pad">
        <SectionTitle eyebrow="Your library" title="Subject standing" aside={<Link className="text-link" to="/subjects">Open library</Link>} />
        <div className="profile-subjects">
          {state.subjects.map((subject) => {
            const percent = subjectProgress(subject);
            const counts = subjectCounts(subject);
            return (
              <div className="profile-subject-row" key={subject.id}>
                <div className="ps-head">
                  <div>
                    <p className="ps-name">{subject.name}</p>
                    <p className="muted-small">
                      {subject.code} · {subject.semester} · exam {formatDate(subject.examDate)}
                    </p>
                  </div>
                  <span className="sp-value">{percent}%</span>
                </div>
                <Bar value={percent} />
                <p className="muted-small">
                  {counts.completed} of {counts.topics} topics complete · {counts.unitsComplete} of {counts.units} units finished
                </p>
              </div>
            );
          })}
          {state.subjects.length === 0 ? (
            <p className="muted">
              No subjects yet. <Link className="text-link" to="/subjects/new">Add your first syllabus</Link>.
            </p>
          ) : null}
        </div>
      </section>
    </div>
  );
}
