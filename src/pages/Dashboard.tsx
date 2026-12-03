import { Link } from 'react-router-dom';
import { Bar, SectionTitle, EmptyNote } from '../components/UI';
import { useStore } from '../lib/store';
import { useAuth } from '../lib/auth';
import {
  greeting,
  nextTopic,
  overallProgress,
  plural,
  sortSubjectsByExam,
  subjectProgress,
} from '../lib/utils';

export default function Dashboard() {
  const { state } = useStore();
  const { user } = useAuth();
  const displayName = (user?.name || state.profile.name || '').trim();
  const subjects = state.subjects;
  const progress = overallProgress(subjects);
  const allTopics = subjects.flatMap((subject) => subject.units.flatMap((unit) => unit.topics));
  const completed = allTopics.filter((topic) => topic.status === 'completed').length;
  const recent = state.recent
    .map((entry) => {
      const subject = subjects.find((item) => item.id === entry.subjectId);
      const unit = subject?.units.find((item) => item.topics.some((topic) => topic.id === entry.topicId));
      const topic = unit?.topics.find((item) => item.id === entry.topicId);
      return subject && unit && topic ? { subject, unit, topic } : null;
    })
    .filter((entry): entry is NonNullable<typeof entry> => entry !== null)
    .slice(0, 3);

  const startHere = subjects.length ? nextTopic(sortSubjectsByExam(subjects)[0]) : undefined;
  const startSubject = subjects.length ? sortSubjectsByExam(subjects)[0] : undefined;
  const semesters = new Set(subjects.map((subject) => subject.semester)).size;

  return (
    <div className="page">
      <header className="page-head dash-head">
        <p className="eyebrow">
          {greeting()} {displayName.split(' ')[0]}
        </p>
        <div className="head-row">
          <div>
            <h1 className="display">Your semester, under control.</h1>
            <p className="page-sub">
              {subjects.length
                ? `${plural(subjects.length, 'subject')}, ${plural(
                    allTopics.length,
                    'topic'
                  )} mapped. Here is what deserves your attention.`
                : 'Add your first subject by uploading a syllabus and SEMAURA will organise your semester.'}
            </p>
          </div>
          <Link className="btn primary" to="/subjects/new">
            + Add Subject
          </Link>
        </div>
      </header>

      <section className="overview-grid" aria-label="Semester overview">
        <div className="panel stat-card">
          <p className="label">Subjects enrolled</p>
          <p className="stat-value">{String(subjects.length).padStart(2, '0')}</p>
          <p className="stat-note">{semesters ? `Across ${plural(semesters, 'semester')}` : 'No subjects yet'}</p>
        </div>
        <div className="panel stat-card">
          <p className="label">Topics completed</p>
          <p className="stat-value">
            {completed}
            <span className="stat-frac">/ {allTopics.length}</span>
          </p>
          <p className="stat-note">{allTopics.length - completed} topics still open</p>
        </div>
        <div className="panel stat-card">
          <p className="label">Study progress</p>
          <p className="stat-value">{progress}%</p>
          <Bar value={progress} />
          <p className="stat-note">Weighted across every unit</p>
        </div>
      </section>

      <section className="dash-section">
        <SectionTitle
          eyebrow="Pick up where you left off"
          title="Continue studying"
          aside={
            startSubject && startHere ? (
              <Link className="text-link" to={`/workspace/${startSubject.id}/${startHere.topic.id}`}>
                Open workspace
              </Link>
            ) : null
          }
        />
        {recent.length ? (
          <div className="continue-grid">
            {recent.map(({ subject, unit, topic }) => {
              const percent = subjectProgress(subject);
              return (
                <Link className="panel study-card" key={topic.id} to={`/workspace/${subject.id}/${topic.id}`}>
                  <div className="card-top">
                    <span className="code-chip">{subject.code}</span>
                    <span className="muted-small">{subject.semester}</span>
                  </div>
                  <h3>{subject.name}</h3>
                  <p className="card-line">
                    <span className="label">Current unit</span>
                    <span>Unit {['I', 'II', 'III', 'IV', 'V'][subject.units.indexOf(unit)]} · {unit.title}</span>
                  </p>
                  <p className="card-line">
                    <span className="label">Last studied</span>
                    <span>{topic.title}</span>
                  </p>
                  <div className="card-foot">
                    <div className="mini-progress">
                      <Bar value={percent} />
                      <span>{percent}% complete</span>
                    </div>
                    <span className="btn ghost sm">Continue studying</span>
                  </div>
                </Link>
              );
            })}
          </div>
        ) : (
          <div className="panel panel-pad">
            <EmptyNote>Nothing studied yet. Open a subject and SEMAURA will remember where you stopped.</EmptyNote>
          </div>
        )}
      </section>

      <section className="dash-section">
        <SectionTitle eyebrow="One click away" title="Quick actions" />
          <div className="quick-grid">
            <Link className="panel quick-card" to={startSubject && startHere ? `/workspace/${startSubject.id}/${startHere.topic.id}` : '/subjects'}>
              <span className="quick-index">01</span>
              <h3>Study a topic</h3>
              <p>Open the next topic in your nearest exam subject and learn it with the AI workspace.</p>
            </Link>
            <Link className="panel quick-card" to="/exam?section=questions">
              <span className="quick-index">02</span>
              <h3>Generate important questions</h3>
              <p>Predicted 2, 8 and 16-mark questions, grouped unit by unit.</p>
            </Link>
            <Link className="panel quick-card" to="/revision">
              <span className="quick-index">03</span>
              <h3>Create revision notes</h3>
              <p>Summaries, formula sheets and definitions for the final pass.</p>
            </Link>
            <Link className="panel quick-card" to="/exam">
              <span className="quick-index">04</span>
              <h3>Start exam preparation</h3>
              <p>Build a study plan from the hours you actually have left.</p>
            </Link>
          </div>
        </section>
    </div>
  );
}
