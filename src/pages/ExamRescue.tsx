import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { EmptyNote, SectionTitle } from '../components/UI';
import { ApiError, api } from '../lib/api';
import { useStore } from '../lib/store';
import { formatDate, minutesText, plural, sortSubjectsByExam } from '../lib/utils';
import type {
  ExamIntensity,
  ExamPlan,
  ExamPlanListItem,
  ExamPlanTask,
  ExamTaskStatus,
} from '../lib/types';

const INTENSITY_OPTIONS: { value: ExamIntensity; label: string }[] = [
  { value: 'focus', label: 'Focus · longer sessions' },
  { value: 'balanced', label: 'Balanced' },
  { value: 'steady', label: 'Steady · shorter sessions' },
];

const BAND_LABELS: Record<ExamPlanTask['priorityBand'], string> = {
  high: 'High priority',
  medium: 'Medium priority',
  low: 'Low priority',
};

function errorMessage(error: unknown, fallback: string) {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error) return error.message;
  return fallback;
}

function daysText(days: number | null) {
  if (days === null) return 'No date';
  if (days < 0) return 'Passed';
  if (days === 0) return 'Exam today';
  return `${days} day(s)`;
}

function hoursText(minutes: number) {
  if (minutes <= 0) return '0 h';
  const hours = minutes / 60;
  return `${hours < 10 ? hours.toFixed(1) : Math.round(hours)} h`;
}

export default function ExamRescue() {
  const { state } = useStore();
  const subjects = useMemo(
    () => sortSubjectsByExam(state.subjects),
    [state.subjects]
  );

  const [subjectId, setSubjectId] = useState(subjects[0]?.id ?? '');
  const subject = subjects.find((item) => item.id === subjectId);

  const [plans, setPlans] = useState<ExamPlanListItem[]>([]);
  const [plan, setPlan] = useState<ExamPlan | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [actionError, setActionError] = useState('');
  const [success, setSuccess] = useState('');

  const [examDate, setExamDate] = useState(subject?.examDate ?? '');
  const [dailyMinutes, setDailyMinutes] = useState('90');
  const [intensity, setIntensity] = useState<ExamIntensity>('balanced');
  const [creating, setCreating] = useState(false);

  const [settingsDate, setSettingsDate] = useState('');
  const [settingsMinutes, setSettingsMinutes] = useState('90');
  const [settingsIntensity, setSettingsIntensity] = useState<ExamIntensity>('balanced');
  const [savingSettings, setSavingSettings] = useState(false);

  const [busyTask, setBusyTask] = useState('');
  const [replanning, setReplanning] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [deleting, setDeleting] = useState(false);

  useEffect(() => {
    if (!subjects.some((item) => item.id === subjectId)) {
      setSubjectId(subjects[0]?.id ?? '');
    }
  }, [subjects, subjectId]);

  useEffect(() => {
    setExamDate(subject?.examDate ?? '');
  }, [subjectId, subject]);

  const loadPlans = useCallback(
    async (selectId?: string) => {
      if (!subjectId) {
        setPlans([]);
        setPlan(null);
        return;
      }
      setLoading(true);
      setError('');
      try {
        const list = await api.listExamPlans(subjectId);
        setPlans(list);
        const target = selectId
          ? list.find((item) => item.id === selectId)
          : list[0];
        if (!target) {
          setPlan(null);
          return;
        }
        setPlan(await api.getExamPlan(target.id));
      } catch (failure) {
        setError(errorMessage(failure, 'Exam plans could not be loaded.'));
        setPlans([]);
        setPlan(null);
      } finally {
        setLoading(false);
      }
    },
    [subjectId]
  );

  useEffect(() => {
    void loadPlans();
  }, [loadPlans]);

  useEffect(() => {
    if (!plan) return;
    setSettingsDate(plan.examDate);
    setSettingsMinutes(String(plan.dailyMinutes));
    setSettingsIntensity(plan.intensity);
  }, [plan]);

  const days = useMemo(() => {
    if (!plan) return [];
    const grouped = new Map<number, ExamPlanTask[]>();
    plan.tasks.forEach((task) => {
      const list = grouped.get(task.day) ?? [];
      list.push(task);
      grouped.set(task.day, list);
    });
    return [...grouped.entries()]
      .sort((left, right) => left[0] - right[0])
      .map(([day, tasks]) => ({
        day,
        date: tasks[0].date,
        tasks,
        minutes: tasks.reduce((sum, task) => sum + task.minutes, 0),
      }));
  }, [plan]);

  const openPlan = async (planId: string) => {
    setLoading(true);
    setError('');
    setActionError('');
    setSuccess('');
    try {
      setPlan(await api.getExamPlan(planId));
    } catch (failure) {
      setActionError(errorMessage(failure, 'That plan could not be opened.'));
    } finally {
      setLoading(false);
      setConfirmDelete(false);
    }
  };

  const createPlan = async () => {
    if (!subjectId) {
      setActionError('Choose a subject first.');
      return;
    }
    if (!examDate) {
      setActionError('Choose the examination date first.');
      return;
    }
    setCreating(true);
    setActionError('');
    setSuccess('');
    try {
      const created = await api.createExamPlan({
        subjectId,
        examDate,
        dailyMinutes: Number(dailyMinutes),
        intensity,
      });
      setPlan(created);
      setSuccess(
        `Plan created. ${created.explanation || 'Priorities were ordered from your current progress.'}`
      );
      setConfirmDelete(false);
      await loadPlans(created.id);
    } catch (failure) {
      setActionError(
        errorMessage(failure, 'The preparation plan could not be created.')
      );
    } finally {
      setCreating(false);
    }
  };

  const setTask = async (task: ExamPlanTask, status: ExamTaskStatus) => {
    if (!plan) return;
    setBusyTask(task.id);
    setActionError('');
    setSuccess('');
    try {
      const updated = await api.updateExamPlanTask(plan.id, task.id, status);
      setPlan(updated);
      if (status === 'completed') {
        setSuccess(
          `Completed “${task.topicTitle}” — ${task.minutes} minutes were logged as study time.`
        );
      }
    } catch (failure) {
      setActionError(
        errorMessage(failure, 'That study session could not be updated.')
      );
    } finally {
      setBusyTask('');
    }
  };

  const replan = async () => {
    if (!plan) return;
    setReplanning(true);
    setActionError('');
    setSuccess('');
    try {
      const updated = await api.replanExamPlan(plan.id, 'Replanned on request');
      setPlan(updated);
      setSuccess(updated.explanation);
      await loadPlans(updated.id);
    } catch (failure) {
      setActionError(errorMessage(failure, 'The plan could not be replanned.'));
    } finally {
      setReplanning(false);
    }
  };

  const applySettings = async () => {
    if (!plan) return;
    setSavingSettings(true);
    setActionError('');
    setSuccess('');
    try {
      const updated = await api.updateExamPlan(plan.id, {
        examDate: settingsDate,
        dailyMinutes: Number(settingsMinutes),
        intensity: settingsIntensity,
      });
      setPlan(updated);
      setSuccess(updated.explanation);
    } catch (failure) {
      setActionError(
        errorMessage(failure, 'The plan settings could not be saved.')
      );
    } finally {
      setSavingSettings(false);
    }
  };

  const toggleArchive = async () => {
    if (!plan) return;
    setActionError('');
    setSuccess('');
    try {
      const updated = await api.updateExamPlan(plan.id, {
        status: plan.status === 'active' ? 'archived' : 'active',
      });
      setPlan(updated);
      setSuccess(
        updated.status === 'archived'
          ? 'Plan archived. Study time already logged stays in Progress Intelligence.'
          : 'Plan reactivated. You can complete sessions again.'
      );
      await loadPlans(updated.id);
    } catch (failure) {
      setActionError(
        errorMessage(failure, 'The plan status could not be changed.')
      );
    }
  };

  const removePlan = async () => {
    if (!plan) return;
    setDeleting(true);
    setActionError('');
    setSuccess('');
    try {
      const response = await api.deleteExamPlan(plan.id);
      setSuccess(response.message);
      setPlan(null);
      setConfirmDelete(false);
      await loadPlans();
    } catch (failure) {
      setActionError(errorMessage(failure, 'The plan could not be deleted.'));
    } finally {
      setDeleting(false);
    }
  };

  if (subjects.length === 0) {
    return (
      <div className="page">
        <header className="page-head">
          <p className="eyebrow">Exam rescue</p>
          <h1 className="display">Exam Rescue</h1>
        </header>
        <div className="panel panel-pad">
          <EmptyNote>
            Exam Rescue builds a preparation plan from a subject's syllabus,
            practice results and uploaded previous year papers. Add a subject
            first.
          </EmptyNote>
          <Link className="btn primary" to="/subjects/new">
            + Add Subject
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div className="page">
      <header className="page-head">
        <p className="eyebrow">Exam rescue</p>
        <div className="head-row">
          <div>
            <h1 className="display">Exam Rescue</h1>
            <p className="page-sub">
              A preparation plan ordered by real evidence — syllabus state,
              practice performance and PYQ frequency — within the hours you
              actually have.
            </p>
          </div>
          <div className="head-chip">
            <span className="label">Subject</span>
            <select
              className="input select tiny"
              value={subjectId}
              onChange={(event) => setSubjectId(event.target.value)}
            >
              {subjects.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.code} · {item.name}
                </option>
              ))}
            </select>
          </div>
        </div>
      </header>

      {error ? (
        <div className="panel panel-pad intel-error" role="alert">
          <p>{error}</p>
          <button
            className="btn ghost sm"
            type="button"
            onClick={() => void loadPlans()}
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

      <section className="panel panel-pad rescue-setup">
        <SectionTitle
          eyebrow="New preparation plan"
          title="Build a plan for the examination"
          aside={
            <span className="muted-small">
              Every session respects your daily study limit
            </span>
          }
        />
        <form
          className="rescue-form"
          onSubmit={(event) => {
            event.preventDefault();
            void createPlan();
          }}
        >
          <div className="intel-form-grid">
            <label className="field">
              <span className="label">Examination date</span>
              <input
                className="input"
                type="date"
                value={examDate}
                onChange={(event) => setExamDate(event.target.value)}
              />
            </label>
            <label className="field">
              <span className="label">Study minutes per day</span>
              <input
                className="input"
                type="number"
                min={15}
                max={720}
                step={5}
                value={dailyMinutes}
                onChange={(event) => setDailyMinutes(event.target.value)}
              />
            </label>
            <label className="field">
              <span className="label">Intensity</span>
              <select
                className="input select"
                value={intensity}
                onChange={(event) =>
                  setIntensity(event.target.value as ExamIntensity)
                }
              >
                {INTENSITY_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <div className="rescue-actions">
            <button
              className="btn primary"
              type="submit"
              disabled={creating || !subjectId}
            >
              {creating ? 'Building plan…' : 'Create preparation plan'}
            </button>
            <span className="muted-small">
              {subject?.examDate
                ? `Syllabus exam date: ${formatDate(subject.examDate)}`
                : 'No examination date is saved on the syllabus yet.'}
            </span>
          </div>
        </form>
      </section>

      {plans.length > 0 ? (
        <div className="rescue-plans" role="list" aria-label="Saved plans">
          {plans.map((item) => (
            <button
              key={item.id}
              type="button"
              role="listitem"
              className={`rescue-plan-chip ${plan?.id === item.id ? 'active' : ''}`}
              onClick={() => {
                if (plan?.id !== item.id) void openPlan(item.id);
              }}
            >
              <span>{formatDate(item.examDate)}</span>
              <span className="muted-small">
                {plural(item.scheduledTopics, 'session')} · {item.status}
              </span>
            </button>
          ))}
        </div>
      ) : null}

      {loading && !plan ? (
        <div className="panel panel-pad">
          <p className="muted">Reading your syllabus and practice evidence…</p>
        </div>
      ) : null}

      {plan ? (
        <>
          <section className="panel panel-pad">
            <div className="rescue-dash-head">
              <div>
                <p className="eyebrow">Exam rescue plan</p>
                <h2>{plan.subjectName}</h2>
                <p className="muted-small">
                  Examination {formatDate(plan.examDate)} ·{' '}
                  {plan.status === 'active' ? 'Active' : 'Archived'} ·{' '}
                  {plan.intensity} intensity · {plan.dailyMinutes} minutes a day
                </p>
              </div>
              <div className="rescue-actions">
                <button
                  className="btn ghost sm"
                  type="button"
                  onClick={() => void replan()}
                  disabled={replanning || plan.status !== 'active'}
                >
                  {replanning ? 'Replanning…' : 'Replan from current progress'}
                </button>
                <button
                  className="btn ghost sm"
                  type="button"
                  onClick={() => void toggleArchive()}
                >
                  {plan.status === 'active' ? 'Archive plan' : 'Reactivate plan'}
                </button>
              </div>
            </div>

            <div className="rescue-metrics">
              <div className="rescue-metric">
                <p className="label">Examination</p>
                <p className="rescue-value">{formatDate(plan.examDate)}</p>
                <p className="muted-small">
                  {daysText(plan.daysRemaining)} remaining
                </p>
              </div>
              <div className="rescue-metric">
                <p className="label">Syllabus coverage</p>
                <p className="rescue-value">{plan.summary.coverage}%</p>
                <p className="muted-small">
                  {plan.summary.completedTopics} of{' '}
                  {plural(plan.summary.totalTopics, 'topic')} completed
                </p>
              </div>
              <div className="rescue-metric">
                <p className="label">Remaining topics</p>
                <p className="rescue-value">{plan.summary.remainingTopics}</p>
                <p className="muted-small">
                  {plan.summary.unscheduledTopics} do not fit the daily limit
                </p>
              </div>
              <div className="rescue-metric">
                <p className="label">Planned study</p>
                <p className="rescue-value">
                  {hoursText(plan.summary.plannedMinutes)}
                </p>
                <p className="muted-small">
                  {plural(plan.summary.scheduledTopics, 'session')} over{' '}
                  {plural(plan.summary.examDays, 'day')}
                </p>
              </div>
              <div className="rescue-metric">
                <p className="label">Plan completion</p>
                <p className="rescue-value">{plan.summary.planCompletion}%</p>
                <p className="muted-small">
                  {plan.summary.completedTasks} completed ·{' '}
                  {plan.summary.pendingTasks} pending
                </p>
              </div>
              <div className="rescue-metric">
                <p className="label">Missed sessions</p>
                <p className="rescue-value">{plan.summary.missedSessions}</p>
                <p className="muted-small">
                  Planned for an earlier day and still pending
                </p>
              </div>
            </div>

            <p className="fine-print">
              {plan.summary.unscheduledTopics > 0
                ? `${plan.summary.unscheduledTopics} topic(s) do not fit before the examination at ${plan.dailyMinutes} minutes a day. Raise the daily minutes, choose a later date, or keep them for revision.`
                : 'Every syllabus topic has a session scheduled before the examination.'}
            </p>

            <div className="rescue-evidence">
              <span>
                PYQ evidence:{' '}
                {plan.evidence.pyqAvailable
                  ? `${plan.evidence.pyqQuestions} question(s) across ${plan.evidence.pyqTopics} topic(s)`
                  : 'unavailable'}
              </span>
              <span>
                Practice sessions submitted: {plan.evidence.practiceSessions}
              </span>
              <span>Uploaded materials: {plan.evidence.materials}</span>
              <span>Saved answers: {plan.evidence.savedAnswers}</span>
            </div>
            <p className="rescue-notice">{plan.notice}</p>
          </section>

          <section className="panel panel-pad">
            <SectionTitle
              eyebrow="Adaptive settings"
              title="Change the date or your daily hours"
              aside={
                <span className="muted-small">
                  A change replans from your current progress
                </span>
              }
            />
            <form
              className="intel-form-grid"
              onSubmit={(event) => {
                event.preventDefault();
                void applySettings();
              }}
            >
              <label className="field">
                <span className="label">Examination date</span>
                <input
                  className="input"
                  type="date"
                  value={settingsDate}
                  onChange={(event) => setSettingsDate(event.target.value)}
                />
              </label>
              <label className="field">
                <span className="label">Study minutes per day</span>
                <input
                  className="input"
                  type="number"
                  min={15}
                  max={720}
                  step={5}
                  value={settingsMinutes}
                  onChange={(event) => setSettingsMinutes(event.target.value)}
                />
              </label>
              <label className="field">
                <span className="label">Intensity</span>
                <select
                  className="input select"
                  value={settingsIntensity}
                  onChange={(event) =>
                    setSettingsIntensity(event.target.value as ExamIntensity)
                  }
                >
                  {INTENSITY_OPTIONS.map((option) => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </select>
              </label>
              <div className="field">
                <span className="label">&nbsp;</span>
                <button
                  className="btn primary sm"
                  type="submit"
                  disabled={savingSettings || plan.status !== 'active'}
                >
                  {savingSettings ? 'Replanning…' : 'Apply and replan'}
                </button>
              </div>
            </form>
            {plan.explanation ? (
              <p className="rescue-explain">{plan.explanation}</p>
            ) : null}
            {plan.lastRevision ? (
              <p className="fine-print">
                Last plan change: {plan.lastRevision.reason} ·{' '}
                {formatDate(plan.lastRevision.createdAt.slice(0, 10))}
              </p>
            ) : null}
          </section>

          <section className="panel panel-pad">
            <SectionTitle
              eyebrow="Daily schedule"
              title="Topic-wise preparation"
              aside={
                <span className="muted-small">
                  {plural(plan.tasks.length, 'session')} ·{' '}
                  {minutesText(plan.summary.plannedMinutes)} planned
                </span>
              }
            />
            {days.length === 0 ? (
              <EmptyNote>
                This plan has no scheduled sessions. Replan it to schedule the
                remaining topics.
              </EmptyNote>
            ) : null}
            {days.map((group) => (
              <section className="rescue-day" key={group.day}>
                <div className="rescue-day-head">
                  <div>
                    <p className="label">Day {group.day}</p>
                    <p className="muted-small">{formatDate(group.date)}</p>
                  </div>
                  <span className="muted-small">
                    {group.minutes} of {plan.dailyMinutes} minutes planned
                  </span>
                </div>
                {group.tasks.map((task) => (
                  <article className="rescue-task" key={task.id}>
                    <span className={`rescue-band ${task.priorityBand}`}>
                      {BAND_LABELS[task.priorityBand]} · {task.priorityScore}
                    </span>
                    <div className="rescue-task-body">
                      <p className="rescue-task-title">{task.topicTitle}</p>
                      <p className="muted-small">
                        {task.unitTitle} · {task.minutes} min · {task.activity}
                      </p>
                      <p className="rescue-task-reason">{task.reason}</p>
                    </div>
                    <div className="rescue-task-actions">
                      {task.status === 'completed' ? (
                        <>
                          <span className="intel-pill ok">Completed</span>
                          <button
                            className="btn ghost sm"
                            type="button"
                            disabled={
                              busyTask === task.id || plan.status !== 'active'
                            }
                            onClick={() => void setTask(task, 'pending')}
                          >
                            Reopen
                          </button>
                        </>
                      ) : (
                        <>
                          {task.status === 'skipped' ? (
                            <span className="intel-pill warn">Skipped</span>
                          ) : null}
                          <button
                            className="btn primary sm"
                            type="button"
                            disabled={
                              busyTask === task.id || plan.status !== 'active'
                            }
                            onClick={() => void setTask(task, 'completed')}
                          >
                            {busyTask === task.id ? 'Saving…' : 'Complete'}
                          </button>
                          <button
                            className="btn ghost sm"
                            type="button"
                            disabled={
                              busyTask === task.id || plan.status !== 'active'
                            }
                            onClick={() => void setTask(task, 'skipped')}
                          >
                            Skip
                          </button>
                        </>
                      )}
                    </div>
                  </article>
                ))}
              </section>
            ))}
            <p className="fine-print">
              Completing a session logs the minutes it asked for as study time.
              Skipping records no time, and the next replan moves the topic.
            </p>
          </section>

          <section className="panel panel-pad rescue-danger">
            <SectionTitle eyebrow="Danger zone" title="Delete this plan" />
            <p className="muted-small">
              Deleting removes the scheduled sessions and the revision history.
              Study time already logged stays in Progress Intelligence.
            </p>
            {confirmDelete ? (
              <div className="rescue-actions">
                <button
                  className="btn ghost sm rescue-danger-btn"
                  type="button"
                  disabled={deleting}
                  onClick={() => void removePlan()}
                >
                  {deleting ? 'Deleting…' : 'Yes, delete this plan'}
                </button>
                <button
                  className="btn ghost sm"
                  type="button"
                  onClick={() => setConfirmDelete(false)}
                >
                  Cancel
                </button>
              </div>
            ) : (
              <button
                className="btn ghost sm rescue-danger-btn"
                type="button"
                onClick={() => setConfirmDelete(true)}
              >
                Delete plan
              </button>
            )}
          </section>
        </>
      ) : loading ? null : (
        <div className="panel panel-pad">
          <EmptyNote>
            No preparation plan yet for this subject. Choose the examination
            date and the minutes you can study each day above; Exam Rescue will
            order the syllabus topics using your practice and PYQ evidence.
          </EmptyNote>
        </div>
      )}
    </div>
  );
}
