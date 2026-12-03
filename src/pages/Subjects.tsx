import { Link } from 'react-router-dom';
import { Bar, EmptyNote } from '../components/UI';
import { useStore } from '../lib/store';
import { formatDate, plural, subjectCounts, subjectProgress } from '../lib/utils';

export default function Subjects() {
  const { state } = useStore();
  const subjects = state.subjects;

  return (
    <div className="page">
      <header className="page-head">
        <p className="eyebrow">Semester library</p>
        <div className="head-row">
          <div>
            <h1 className="display">My Subjects</h1>
            <p className="page-sub">Every syllabus you have added, with its units, topics and exam date in one place.</p>
          </div>
          <Link className="btn primary" to="/subjects/new">
            + Add New Subject
          </Link>
        </div>
      </header>

      {subjects.length === 0 ? (
        <div className="panel panel-pad">
          <EmptyNote>No subjects yet. Add your syllabus and SEMAURA will map the semester for you.</EmptyNote>
        </div>
      ) : (
        <div className="subjects-grid">
          {subjects.map((subject) => {
            const counts = subjectCounts(subject);
            const percent = subjectProgress(subject);
            return (
              <Link className="panel subject-card" key={subject.id} to={`/subjects/${subject.id}`}>
                <div className="card-top">
                  <span className="code-chip">{subject.code}</span>
                  <span className="muted-small">{subject.semester}</span>
                </div>
                <h3>{subject.name}</h3>
                <div className="subject-meta">
                  <span>
                    <span className="label">Units</span>
                    {counts.units}
                  </span>
                  <span>
                    <span className="label">Topics</span>
                    {counts.topics}
                  </span>
                  <span>
                    <span className="label">Exam</span>
                    {subject.examDate ? formatDate(subject.examDate) : '—'}
                  </span>
                </div>
                <div className="card-foot">
                  <div className="mini-progress">
                    <Bar value={percent} />
                    <span>
                      {percent}% · {counts.completed} of {plural(counts.topics, 'topic')} complete
                    </span>
                  </div>
                  <span className="btn ghost sm">Open syllabus</span>
                </div>
              </Link>
            );
          })}

          <Link className="add-card" to="/subjects/new">
            <span className="add-mark">+</span>
            <span className="add-title">Add new subject</span>
            <span className="add-copy">Upload a syllabus PDF and let SEMAURA structure the semester.</span>
          </Link>
        </div>
      )}
    </div>
  );
}
