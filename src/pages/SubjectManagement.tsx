import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { EmptyNote } from '../components/UI';
import { ApiError, api } from '../lib/api';
import { useStore } from '../lib/store';
import type { Subject, SubjectCounts } from '../lib/types';

function errorMessage(error: unknown, fallback: string) {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error) return error.message;
  return fallback;
}

function formatStamp(iso: string) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return 'today';
  return date.toLocaleDateString('en-GB', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
  });
}

function CountRow({ label, value }: { label: string; value: number }) {
  return (
    <div className="submgmt-count">
      <span className="submgmt-count-value">{value}</span>
      <span className="submgmt-count-label">{label}</span>
    </div>
  );
}

export default function SubjectManagement() {
  const { state, forgetSubject } = useStore();
  const subjects = useMemo(() => state.subjects, [state.subjects]);
  const librarySubjects = useMemo(() => subjects, [subjects]);

  const [counts, setCounts] = useState<Record<string, SubjectCounts>>({});
  const [countsError, setCountsError] = useState('');
  const [loadingCounts, setLoadingCounts] = useState(true);
  const [loadedAt, setLoadedAt] = useState<string>('');

  const [dialog, setDialog] = useState<Subject | null>(null);
  const [dialogCounts, setDialogCounts] = useState<SubjectCounts | null>(null);
  const [dialogError, setDialogError] = useState('');
  const [loadingDialog, setLoadingDialog] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [notice, setNotice] = useState('');
  const [failure, setFailure] = useState('');

  const loadCounts = useCallback(async () => {
    if (librarySubjects.length === 0) {
      setCounts({});
      setCountsError('');
      setLoadingCounts(false);
      return;
    }
    setLoadingCounts(true);
    setCountsError('');
    const entries = await Promise.all(
      librarySubjects.map(async (subject) => {
        try {
          return [subject.id, await api.subjectCounts(subject.id)] as const;
        } catch (error) {
          return [subject.id, null, errorMessage(error, 'Counts unavailable')] as const;
        }
      })
    );
    const next: Record<string, SubjectCounts> = {};
    let firstError = '';
    for (const [id, payload, message] of entries) {
      if (payload) next[id] = payload;
      else if (!firstError) firstError = message ?? 'Counts unavailable';
    }
    setCounts(next);
    setCountsError(firstError);
    setLoadingCounts(false);
    setLoadedAt(new Date().toISOString());
  }, [librarySubjects]);

  useEffect(() => {
    void loadCounts();
  }, [loadCounts]);

  const openDialog = async (subject: Subject) => {
    setDialog(subject);
    setDialogCounts(counts[subject.id] ?? null);
    setDialogError('');
    setConfirmed(false);
    setDeleting(false);
    setNotice('');
    setFailure('');
    setLoadingDialog(true);
    try {
      const payload = await api.subjectCounts(subject.id);
      setDialogCounts(payload);
      setCounts((current) => ({ ...current, [subject.id]: payload }));
    } catch (error) {
      setDialogError(
        errorMessage(error, 'The subject usage could not be loaded. Retry to continue.')
      );
    } finally {
      setLoadingDialog(false);
    }
  };

  const closeDialog = () => {
    if (deleting) return;
    setDialog(null);
    setDialogCounts(null);
    setConfirmed(false);
    setDialogError('');
  };

  const deleteSubject = async () => {
    if (!dialog || !confirmed || deleting) return;
    setDeleting(true);
    setFailure('');
    setNotice('');
    try {
      const response = await api.deleteSubject(dialog.id);
      forgetSubject(dialog.id);
      setCounts((current) => {
        const next = { ...current };
        delete next[dialog.id];
        return next;
      });
      setDialog(null);
      setDialogCounts(null);
      setConfirmed(false);
      setDeleting(false);
      setNotice(response.message);
      void loadCounts();
    } catch (error) {
      setDeleting(false);
      setConfirmed(false);
      setFailure(
        `${errorMessage(error, 'The subject could not be deleted.')} The subject was kept and nothing else was removed.`
      );
    }
  };

  return (
    <div className="page">
      <header className="page-head">
        <p className="eyebrow">Application-wide subject library</p>
        <div className="head-row">
          <div>
            <h1 className="display">Subject Management</h1>
            <p className="page-sub">
              Every subject and everything attached to it across SEMAURA. Deleting a
              subject permanently removes its syllabus, study materials, question
              papers, question-bank records and practice data.
            </p>
          </div>
          <Link className="btn primary" to="/subjects/new">
            Add new subject
          </Link>
        </div>
      </header>

      {notice ? <p className="save-notice qi-notice-inline">{notice}</p> : null}
      {failure ? <p className="form-error qi-notice-inline">{failure}</p> : null}
      {countsError ? (
        <div className="panel panel-pad submgmt-notice">
          <p className="form-error">{countsError}</p>
          <button type="button" className="btn ghost sm" onClick={() => void loadCounts()}>
            Reload counts
          </button>
        </div>
      ) : null}

      {subjects.length === 0 ? (
        <div className="panel panel-pad">
          <EmptyNote>
            No subjects yet. Add a subject from its syllabus, then manage it here.
          </EmptyNote>
        </div>
      ) : (
        <div className="submgmt-grid">
          {subjects.map((subject) => {
            const usage = counts[subject.id];
            return (
              <article className="panel submgmt-card" key={subject.id}>
                <div className="submgmt-head">
                  <div>
                    <span className="code-chip">{subject.code || 'SEM 000'}</span>
                    <h2 className="submgmt-title">{subject.name}</h2>
                    <p className="muted-small">
                      {subject.semester || 'Semester not set'} · added{' '}
                      {formatStamp(subject.createdAt)}
                    </p>
                  </div>
                  <Link className="btn ghost sm" to={`/subjects/${subject.id}`}>
                    Open syllabus
                  </Link>
                </div>

                {usage ? (
                  <div className="submgmt-counts">
                    <CountRow label="Units" value={usage.units} />
                    <CountRow label="Topics" value={usage.topics} />
                    <CountRow label="Study materials" value={usage.materials} />
                    <CountRow label="PYQ papers" value={usage.papers} />
                    <CountRow label="Question bank" value={usage.questions} />
                    <CountRow label="Practice sets" value={usage.practiceSets} />
                    <CountRow label="Practice sessions" value={usage.practiceSessions} />
                    <CountRow label="Conversations" value={usage.chatSessions} />
                  </div>
                ) : (
                  <p className="muted-small">
                    {loadingCounts ? 'Reading the subject usage.' : 'Usage not loaded.'}
                  </p>
                )}

                <div className="submgmt-foot">
                  <p className="fine-print">
                    Deletion also removes saved answers, generated answers and every
                    uploaded file that belongs to this subject.
                  </p>
                  <button
                    type="button"
                    className="btn ghost sm submgmt-delete"
                    onClick={() => void openDialog(subject)}
                  >
                    Delete subject
                  </button>
                </div>
              </article>
            );
          })}
        </div>
      )}

      {loadedAt && subjects.length > 0 ? (
        <p className="fine-print submgmt-stamp">
          Counts loaded {formatStamp(loadedAt)}
          {loadingCounts ? ' · refreshing' : ''}
        </p>
      ) : null}

      {dialog ? (
        <div className="submgmt-dialog-scrim" role="dialog" aria-modal="true" aria-label="Delete subject">
          <div className="panel panel-pad submgmt-dialog">
            <p className="label">Delete subject permanently</p>
            <h2 className="qi-panel-title">{dialog.name}</h2>
            <p className="muted-small">
              This subject and everything listed below will be removed from SEMAURA.
            </p>

            {dialogError ? <p className="form-error">{dialogError}</p> : null}

            {dialogCounts ? (
              <div className="submgmt-counts">
                <CountRow label="Units" value={dialogCounts.units} />
                <CountRow label="Topics" value={dialogCounts.topics} />
                <CountRow label="Subtopics" value={dialogCounts.subtopics} />
                <CountRow label="Study materials" value={dialogCounts.materials} />
                <CountRow label="PYQ papers" value={dialogCounts.papers} />
                <CountRow label="PYQ questions" value={dialogCounts.pyqQuestions} />
                <CountRow label="Question bank" value={dialogCounts.questions} />
                <CountRow label="Practice sets" value={dialogCounts.practiceSets} />
                <CountRow label="Practice sessions" value={dialogCounts.practiceSessions} />
                <CountRow label="Saved answers" value={dialogCounts.answers} />
                <CountRow label="Practice results" value={dialogCounts.results} />
                <CountRow label="Saved AI answers" value={dialogCounts.savedAnswers} />
                <CountRow label="Conversations" value={dialogCounts.chatSessions} />
                <CountRow label="Uploaded files" value={dialogCounts.files} />
              </div>
            ) : (
              <p className="muted-small">
                {loadingDialog
                  ? 'Reading the associated data.'
                  : 'The associated data could not be read.'}
              </p>
            )}

            <p className="qi-warning submgmt-warning">
              Deleting this subject will permanently delete its associated syllabus,
              study materials, question papers, question-bank records and practice
              data. This action cannot be undone.
            </p>

            <label className="qi-toggle submgmt-confirm">
              <input
                type="checkbox"
                checked={confirmed}
                onChange={(event) => setConfirmed(event.target.checked)}
                disabled={deleting || !dialogCounts}
              />
              <span>
                I understand that {dialog.name} and its data cannot be recovered.
              </span>
            </label>

            <div className="qi-confirm-actions">
              <button
                type="button"
                className="btn ghost sm"
                onClick={closeDialog}
                disabled={deleting}
              >
                Keep subject
              </button>
              <button
                type="button"
                className="btn primary sm submgmt-confirm-delete"
                onClick={() => void deleteSubject()}
                disabled={deleting || !confirmed || !dialogCounts}
              >
                {deleting ? 'Deleting subject' : 'Delete subject permanently'}
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
