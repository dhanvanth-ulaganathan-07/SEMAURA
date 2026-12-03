import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { Bar, EmptyNote, SectionTitle } from '../components/UI';
import { ApiError, api } from '../lib/api';
import { useStore } from '../lib/store';
import { minutesText, plural, sortSubjectsByExam } from '../lib/utils';
import type {
  StudyActivityKind,
  SubjectProgress,
  TopicProgressStatus,
} from '../lib/types';

const STATUS_CHOICES: { value: TopicProgressStatus; label: string }[] = [
  { value: 'not_started', label: 'Not started' },
  { value: 'in_progress', label: 'In progress' },
  { value: 'completed', label: 'Completed' },
  { value: 'needs_revision', label: 'Needs revision' },
];

const KIND_LABELS: Record<StudyActivityKind, string> = {
  study: 'Studied a concept',
  material: 'Read uploaded material',
  practice: 'Answered practice questions',
  revision: 'Revised a topic',
  prepare: 'Prepared for an exam',
  plan: 'Completed an exam plan session',
};

const ACTIVITY_KINDS: StudyActivityKind[] = [
  'study',
  'material',
  'practice',
  'revision',
];

function errorMessage(error: unknown, fallback: string) {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error) return error.message;
  return fallback;
}

function accuracyText(accuracy: number | null) {
  return accuracy === null ? 'Insufficient data' : `${Math.round(accuracy * 100)}%`;
}

function stamp(iso: string | null) {
  if (!iso) return 'Not studied yet';
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return 'Not studied yet';
  return date.toLocaleDateString('en-GB', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
  });
}

function uniqueKey() {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return `ui-${crypto.randomUUID()}`;
  }
  return `ui-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`;
}

export default function ProgressIntelligence() {
  const { state } = useStore();
  const subjects = useMemo(
    () => sortSubjectsByExam(state.subjects),
    [state.subjects]
  );

  const [subjectId, setSubjectId] = useState(subjects[0]?.id ?? '');
  const [progress, setProgress] = useState<SubjectProgress | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [actionError, setActionError] = useState('');
  const [success, setSuccess] = useState('');
  const [resetOpen, setResetOpen] = useState(false);
  const [resetting, setResetting] = useState(false);
  const [busyTopic, setBusyTopic] = useState('');
  const [reloadKey, setReloadKey] = useState(0);

  const draftKey = useRef('');
  const [logTopicId, setLogTopicId] = useState('');
  const [logKind, setLogKind] = useState<StudyActivityKind>('study');
  const [logMinutes, setLogMinutes] = useState('30');
  const [logNote, setLogNote] = useState('');
  const [logging, setLogging] = useState(false);

  useEffect(() => {
    if (!subjects.some((subject) => subject.id === subjectId)) {
      setSubjectId(subjects[0]?.id ?? '');
    }
  }, [subjects, subjectId]);

  useEffect(() => {
    if (!subjectId) {
      setProgress(null);
      setError('');
      return;
    }
    let cancelled = false;
    setLoading(true);
    setError('');
    setActionError('');
    api
      .subjectProgress(subjectId)
      .then((payload) => {
        if (!cancelled) setProgress(payload);
      })
      .catch((failure: unknown) => {
        if (cancelled) return;
        setProgress(null);
        setError(errorMessage(failure, 'Progress could not be loaded.'));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [subjectId, reloadKey]);

  useEffect(() => {
    if (!progress || progress.topics.length === 0) {
      setLogTopicId('');
      return;
    }
    if (!progress.topics.some((topic) => topic.topicId === logTopicId)) {
      const next =
        progress.topics.find((topic) => topic.status !== 'completed') ??
        progress.topics[0];
      setLogTopicId(next ? next.topicId : '');
    }
  }, [progress, logTopicId]);

  const changeStatus = async (topicId: string, status: TopicProgressStatus) => {
    if (!progress) return;
    setBusyTopic(topicId);
    setActionError('');
    setSuccess('');
    try {
      await api.updateTopicProgress(progress.subjectId, topicId, status);
      setSuccess('Topic state saved to Progress Intelligence.');
      setReloadKey((key) => key + 1);
    } catch (failure) {
      setActionError(
        errorMessage(failure, 'The topic state could not be saved.')
      );
    } finally {
      setBusyTopic('');
    }
  };

  const handleResetProgress = async () => {
    setResetting(true);
    setActionError('');
    setSuccess('');
    try {
      const result = await api.resetProgress();
      setResetOpen(false);
      setSuccess(result.message);
      setReloadKey((key) => key + 1);
    } catch (failure) {
      setActionError(
        errorMessage(failure, 'Progress could not be reset.')
      );
    } finally {
      setResetting(false);
    }
  };

  const submitActivity = useCallback(async () => {
    if (!progress || !logTopicId) {
      setActionError('Choose a topic before recording study time.');
      return;
    }
    const minutes = Number(logMinutes);
    if (!Number.isFinite(minutes) || minutes < 1 || minutes > 600) {
      setActionError('Enter the minutes you actually studied, between 1 and 600.');
      return;
    }
    if (!draftKey.current) draftKey.current = uniqueKey();
    setLogging(true);
    setActionError('');
    setSuccess('');
    try {
      const result = await api.logStudyActivity(progress.subjectId, logTopicId, {
        kind: logKind,
        minutes: Math.round(minutes),
        note: logNote.trim(),
        duplicateKey: draftKey.current,
      });
      draftKey.current = '';
      setLogNote('');
      setSuccess(
        result.duplicate
          ? 'That session was already recorded, so it was not counted twice.'
          : `Logged ${Math.round(minutes)} minutes of study.`
      );
      setReloadKey((key) => key + 1);
    } catch (failure) {
      setActionError(
        errorMessage(failure, 'Study time could not be recorded.')
      );
    } finally {
      setLogging(false);
    }
  }, [progress, logTopicId, logKind, logMinutes, logNote]);

  if (subjects.length === 0) {
    return (
      <div className="page">
        <header className="page-head">
          <p className="eyebrow">Progress intelligence</p>
          <h1 className="display">Progress Intelligence</h1>
        </header>
        <div className="panel panel-pad">
          <EmptyNote>
            Progress Intelligence measures the syllabus and practice records of a
            subject you add. Add a subject with its syllabus PDF first.
          </EmptyNote>
          <Link className="btn primary" to="/subjects/new">
            + Add Subject
          </Link>
        </div>
      </div>
    );
  }

  const summary = progress?.summary;
  const practice = progress?.practice;
  const study = progress?.study;
  const topPractice = progress
    ? [...progress.topics]
        .filter((topic) => topic.practice.mcqScorable > 0)
        .sort(
          (a, b) =>
            b.practice.mcqScorable - a.practice.mcqScorable ||
            a.topicName.localeCompare(b.topicName)
        )
        .slice(0, 6)
    : [];

  return (
    <div className="page">
      <header className="page-head">
        <p className="eyebrow">Progress intelligence</p>
        <div className="head-row">
          <div>
            <h1 className="display">Progress Intelligence</h1>
            <p className="page-sub">
              Syllabus coverage, topic mastery and weak areas from your own
              uploaded syllabus and practice attempts — never an invented score.
            </p>
          </div>
          <div className="head-chip">
            <span className="label">Subject</span>
            <select
              className="input select tiny"
              value={subjectId}
              onChange={(event) => setSubjectId(event.target.value)}
            >
              {subjects.map((subject) => (
                <option key={subject.id} value={subject.id}>
                  {subject.code} · {subject.name}
                </option>
              ))}
            </select>
          </div>
          <button
            type="button"
            className="btn ghost sm rescue-danger-btn"
            onClick={() => {
              setActionError('');
              setSuccess('');
              setResetOpen(true);
            }}
          >
            Reset my progress
          </button>
        </div>
      </header>

      {error ? (
        <div className="panel panel-pad intel-error" role="alert">
          <p>{error}</p>
          <button
            className="btn ghost sm"
            type="button"
            onClick={() => setReloadKey((key) => key + 1)}
          >
            Try again
          </button>
        </div>
      ) : null}

      {actionError ? (
        <div className="panel panel-pad intel-error" role="alert">
          <p>{actionError}</p>
        </div>
      ) : null}

      {success ? (
        <div className="panel panel-pad intel-success" role="status">
          <p>{success}</p>
        </div>
      ) : null}

      {loading && !progress ? (
        <div className="panel panel-pad">
          <p className="muted">Reading your syllabus and practice records…</p>
        </div>
      ) : null}

      {progress && summary && practice && study ? (
        <>
          <section className="intel-stats" aria-label="Progress overview">
            <div className="panel intel-stat">
              <p className="label">Syllabus coverage</p>
              <p className="intel-value">
                {summary.coverage}
                <span>%</span>
              </p>
              <Bar value={summary.coverage} tone={summary.coverage >= 70 ? 'ok' : 'violet'} />
              <p className="muted-small">
                {summary.completed} of {plural(summary.topics, 'topic')} completed
              </p>
            </div>
            <div className="panel intel-stat">
              <p className="label">Weak topics</p>
              <p className="intel-value">{summary.weak}</p>
              <p className="muted-small">
                Each reason is listed below, with the evidence behind it
              </p>
            </div>
            <div className="panel intel-stat">
              <p className="label">MCQ accuracy</p>
              <p className="intel-value">
                {practice.accuracy === null ? '—' : Math.round(practice.accuracy * 100)}
                {practice.accuracy === null ? null : <span>%</span>}
              </p>
              <p className="muted-small">
                {practice.mcqScorable > 0
                  ? `${practice.mcqCorrect} correct of ${practice.mcqScorable} scored question(s)`
                  : 'Insufficient practice data'}
              </p>
            </div>
            <div className="panel intel-stat">
              <p className="label">Study time logged</p>
              <p className="intel-value intel-value-text">
                {minutesText(study.minutes)}
              </p>
              <p className="muted-small">
                {plural(study.sessions, 'session')} ·{' '}
                {plural(practice.submittedSessions, 'practice session')}
              </p>
            </div>
          </section>

          <div className="intel-split">
            <section className="panel panel-pad">
              <SectionTitle eyebrow="By unit" title="Unit-wise coverage" />
              <div className="intel-units">
                {progress.units.map((unit) => (
                  <div className="intel-unit" key={unit.unitId}>
                    <div className="intel-unit-head">
                      <div>
                        <p className="intel-unit-name">
                          Unit {unit.unitNumber} · {unit.unitTitle}
                        </p>
                        <p className="muted-small">
                          {unit.completed}/{unit.topics} completed ·{' '}
                          {unit.needsRevision} for revision · {unit.weak} weak
                          {unit.hasMaterial ? ' · material uploaded' : ''}
                        </p>
                      </div>
                      <span className="intel-coverage">{unit.coverage}%</span>
                    </div>
                    <Bar
                      value={unit.coverage}
                      tone={unit.coverage >= 70 ? 'ok' : 'violet'}
                    />
                  </div>
                ))}
                {progress.units.length === 0 ? (
                  <p className="muted">This syllabus has no units yet.</p>
                ) : null}
              </div>
            </section>

            <section className="panel panel-pad">
              <SectionTitle eyebrow="Practice" title="Practice performance" />
              <div className="intel-practice">
                <div className="intel-practice-row">
                  <span>Attempted answers</span>
                  <span>{practice.attempts}</span>
                </div>
                <div className="intel-practice-row">
                  <span>Scored multiple-choice</span>
                  <span>
                    {practice.mcqCorrect}/{practice.mcqScorable}
                  </span>
                </div>
                <div className="intel-practice-row">
                  <span>Multiple-choice without a key</span>
                  <span>{practice.mcqUnscored}</span>
                </div>
                <div className="intel-practice-row">
                  <span>Written answers saved</span>
                  <span>{practice.writtenAttempts}</span>
                </div>
              </div>
              <p className="fine-print">
                Written answers are saved for you to review but are never marked
                automatically, so they do not raise mastery.
              </p>
              <div className="intel-practice-topics">
                {topPractice.map((topic) => (
                  <div className="intel-practice-row" key={topic.topicId}>
                    <span>{topic.topicName}</span>
                    <span>
                      {accuracyText(topic.practice.accuracy)} ·{' '}
                      {topic.practice.mcqScorable} scored
                    </span>
                  </div>
                ))}
                {topPractice.length === 0 ? (
                  <p className="muted-small">
                    No scored multiple-choice attempts in this subject yet.
                  </p>
                ) : null}
              </div>
            </section>
          </div>

          <section className="panel panel-pad">
            <SectionTitle
              eyebrow="Every topic"
              title="Topic progress and mastery"
              aside={
                <span className="muted-small">
                  {summary.completed} completed · {summary.inProgress} in
                  progress · {summary.needsRevision} for revision
                </span>
              }
            />
            <div className="intel-topic-list">
              {progress.topics.map((topic) => (
                <div className="intel-topic" key={topic.topicId}>
                  <div className="intel-topic-head">
                    <div>
                      <p className="intel-topic-title">{topic.topicName}</p>
                      <p className="muted-small">
                        Unit {topic.unitNumber} · {topic.unitTitle} ·{' '}
                        {minutesText(topic.study.minutes)} studied ·{' '}
                        {stamp(topic.study.lastStudiedAt)}
                      </p>
                    </div>
                    <div className="intel-topic-controls">
                      <label className="intel-state">
                        <span className="label">State</span>
                        <select
                          className="input select tiny"
                          value={topic.status}
                          disabled={busyTopic === topic.topicId}
                          onChange={(event) =>
                            void changeStatus(
                              topic.topicId,
                              event.target.value as TopicProgressStatus
                            )
                          }
                        >
                          {STATUS_CHOICES.map((choice) => (
                            <option key={choice.value} value={choice.value}>
                              {choice.label}
                            </option>
                          ))}
                        </select>
                      </label>
                      <span
                        className={`intel-pill ${
                          topic.mastery.score === null
                            ? ''
                            : topic.mastery.score >= 70
                            ? 'ok'
                            : 'warn'
                        }`}
                      >
                        {topic.mastery.score === null
                          ? 'Insufficient practice data'
                          : `Mastery ${topic.mastery.score}% · ${topic.mastery.confidence} confidence`}
                      </span>
                    </div>
                  </div>
                  <p className="muted-small">{topic.mastery.note}</p>
                  {topic.weak.isWeak ? (
                    <ul className="intel-reasons">
                      {topic.weak.reasons.map((reason) => (
                        <li className="intel-reason" key={reason}>
                          {reason}
                        </li>
                      ))}
                    </ul>
                  ) : null}
                  <p className="intel-recommendation">{topic.recommendation}</p>
                </div>
              ))}
              {progress.topics.length === 0 ? (
                <p className="muted">
                  This syllabus has no topics yet. Check the extracted syllabus.
                </p>
              ) : null}
            </div>
          </section>

          <div className="intel-split">
            <section className="panel panel-pad">
              <SectionTitle
                eyebrow="Where to start"
                title="Weak topics"
                aside={
                  <span className="muted-small">
                    {progress.weakTopics.length} topic(s)
                  </span>
                }
              />
              <div className="intel-weak">
                {progress.weakTopics.slice(0, 8).map((topic) => (
                  <div className="intel-weak-row" key={topic.topicId}>
                    <p className="intel-weak-title">
                      {topic.topicName}
                      <span className="muted-small">
                        {' '}
                        · Unit {topic.unitNumber}
                      </span>
                    </p>
                    <p className="muted-small">{topic.weak.reasons.join(' · ')}</p>
                    <p className="intel-recommendation">{topic.recommendation}</p>
                  </div>
                ))}
                {progress.weakTopics.length === 0 ? (
                  <p className="muted">
                    Nothing is weak right now. Keep practising to hold mastery.
                  </p>
                ) : null}
                {progress.weakTopics.length > 8 ? (
                  <p className="muted-small">
                    + {progress.weakTopics.length - 8} more topic(s) in the full
                    list above.
                  </p>
                ) : null}
              </div>
            </section>

            <section className="panel panel-pad">
              <SectionTitle
                eyebrow="Time spent"
                title="Study activity"
                aside={
                  <span className="muted-small">
                    {minutesText(study.minutes)} total
                  </span>
                }
              />
              <form
                className="intel-form"
                onSubmit={(event) => {
                  event.preventDefault();
                  void submitActivity();
                }}
              >
                <div className="intel-form-grid">
                  <label className="field">
                    <span className="label">Topic</span>
                    <select
                      className="input select"
                      value={logTopicId}
                      onChange={(event) => setLogTopicId(event.target.value)}
                    >
                      {progress.topics.map((topic) => (
                        <option key={topic.topicId} value={topic.topicId}>
                          {topic.topicName}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="field">
                    <span className="label">Activity</span>
                    <select
                      className="input select"
                      value={logKind}
                      onChange={(event) =>
                        setLogKind(event.target.value as StudyActivityKind)
                      }
                    >
                      {ACTIVITY_KINDS.map((kind) => (
                        <option key={kind} value={kind}>
                          {KIND_LABELS[kind]}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="field">
                    <span className="label">Minutes</span>
                    <input
                      className="input"
                      type="number"
                      min={1}
                      max={600}
                      step={1}
                      value={logMinutes}
                      onChange={(event) => setLogMinutes(event.target.value)}
                    />
                  </label>
                </div>
                <label className="field">
                  <span className="label">Note (optional)</span>
                  <input
                    className="input"
                    maxLength={300}
                    value={logNote}
                    onChange={(event) => setLogNote(event.target.value)}
                    placeholder="What you practised or revised"
                  />
                </label>
                <button
                  className="btn primary sm"
                  type="submit"
                  disabled={logging || !logTopicId}
                >
                  {logging ? 'Recording…' : 'Record study time'}
                </button>
              </form>

              <div className="intel-activity">
                {progress.activities.map((activity) => {
                  const topic = progress.topics.find(
                    (entry) => entry.topicId === activity.topicId
                  );
                  return (
                    <div className="intel-activity-row" key={activity.id}>
                      <span>
                        {KIND_LABELS[activity.kind]}
                        {topic ? ` · ${topic.topicName}` : ''}
                        {activity.note ? (
                          <span className="muted-small"> — {activity.note}</span>
                        ) : null}
                      </span>
                      <span className="muted-small">
                        {activity.minutes} min · {stamp(activity.createdAt)}
                      </span>
                    </div>
                  );
                })}
                {progress.activities.length === 0 ? (
                  <p className="muted-small">
                    No study time logged yet. Record a session above, or complete
                    an exam plan session.
                  </p>
                ) : null}
              </div>
              <p className="fine-print">
                Only time you log is counted. Nothing is estimated from opening a
                page.
              </p>
            </section>
          </div>

          <p className="fine-print">{progress.notice}</p>
        </>
      ) : null}

      {resetOpen ? (
        <div className="intel-modal-backdrop" role="dialog" aria-modal="true">
          <div className="panel panel-pad intel-modal">
            <p className="eyebrow">Reset my progress</p>
            <h2 className="display intel-modal-title">Start tracking from zero?</h2>
            <p className="muted">
              This resets all learner-generated progress across every subject:
              topic completion and in-progress states, revision flags, study
              activity history and study time, practice attempts, answers and
              results, and Exam Rescue session completion.
            </p>
            <p className="muted">
              Nothing else changes: subjects, syllabus, units, topics, uploaded
              materials, PYQ papers and questions, the question bank, practice
              sets, saved answers, generated content and conversations stay
              exactly as they are. Exam plans keep their configuration, but their
              sessions return to pending.
            </p>
            <div className="intel-modal-actions">
              <button
                type="button"
                className="btn ghost sm"
                onClick={() => setResetOpen(false)}
                disabled={resetting}
              >
                Cancel
              </button>
              <button
                type="button"
                className="btn primary sm rescue-danger-btn"
                onClick={() => void handleResetProgress()}
                disabled={resetting}
              >
                {resetting ? 'Resetting…' : 'Reset my progress'}
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
