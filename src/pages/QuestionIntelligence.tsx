import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { Bar, EmptyNote } from '../components/UI';
import { ApiError, api } from '../lib/api';
import { useStore } from '../lib/store';
import type {
  GeneratedQuestions,
  PracticeResults,
  PracticeSession,
  PracticeSessionInfo,
  PracticeSet,
  PracticeSetConfig,
  PracticeSetItem,
  PyqEvidence,
  QuestionBankEntry,
  QuestionDifficulty,
  QuestionReviewStatus,
  QuestionSource,
  QuestionType,
} from '../lib/types';

type TabId = 'bank' | 'generate' | 'sets' | 'practice' | 'performance';

const TABS: { id: TabId; label: string }[] = [
  { id: 'bank', label: 'Question bank' },
  { id: 'generate', label: 'Generate questions' },
  { id: 'sets', label: 'Practice sets' },
  { id: 'practice', label: 'Practice' },
  { id: 'performance', label: 'Performance' },
];

const SOURCE_LABELS: Record<QuestionSource, string> = {
  pyq: 'PYQ',
  ai_generated: 'AI generated',
  manual: 'Manual',
};

const DIFFICULTY_LABELS: Record<QuestionDifficulty, string> = {
  easy: 'Easy',
  medium: 'Medium',
  hard: 'Hard',
};

const TYPE_LABELS: Record<QuestionType, string> = {
  short_answer: 'Short answer',
  descriptive: 'Descriptive',
  application: 'Application',
  scenario: 'Scenario',
  problem_solving: 'Problem solving',
  multiple_choice: 'Multiple choice',
};

const REVIEW_LABELS: Record<QuestionReviewStatus, string> = {
  pending: 'Awaiting review',
  approved: 'Approved',
  rejected: 'Discarded',
};

const LETTERS = 'ABCDEF';
const MARK_CHOICES = [2, 8, 16];

function errorMessage(error: unknown, fallback: string) {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error) return error.message;
  return fallback;
}

function marksText(marks: number | null) {
  if (marks === null) return 'Marks not set';
  return `${marks} ${marks === 1 ? 'mark' : 'marks'}`;
}

function formatStamp(iso: string) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return 'Just now';
  return date.toLocaleDateString('en-GB', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
  });
}

function scopeLabel(entry: QuestionBankEntry) {
  if (entry.unitNumber && entry.unitTitle) {
    return `Unit ${entry.unitNumber} · ${entry.unitTitle}`;
  }
  return entry.unitTitle || 'Whole subject';
}

function sourceDetail(entry: QuestionBankEntry) {
  if (entry.source === 'pyq') {
    const parts = [entry.sourceYear ? String(entry.sourceYear) : '', entry.paperName ?? ''];
    return parts.filter(Boolean).join(' · ') || 'Previous year paper';
  }
  if (entry.source === 'ai_generated') return 'AI-generated practice';
  return 'Added by you';
}

function tabsFor(options: string[]) {
  return options.map((_, index) => LETTERS[index]);
}

function PerformanceRows({
  rows,
  title,
  note,
}: {
  rows: PracticeResults['topicBreakdown'];
  title: string;
  note: string;
}) {
  return (
    <div className="qi-breakdown">
      <p className="label">{title}</p>
      {rows.length === 0 ? (
        <p className="muted-small">Nothing to show yet.</p>
      ) : (
        <ul className="qi-breakdown-list">
          {rows.map((row) => (
            <li key={row.label}>
              <div className="qi-breakdown-head">
                <span className="qi-breakdown-label">{row.label}</span>
                <span className="muted-small">
                  {row.attempted}/{row.total} attempted
                  {row.scorable > 0
                    ? ` · ${row.correct}/${row.scorable} correct`
                    : ' · not auto-scored'}
                </span>
              </div>
              <span className="qi-bar-track" aria-hidden="true">
                <span
                  className="qi-bar-fill"
                  style={{
                    width:
                      row.total > 0
                        ? `${Math.max(2, Math.round((row.attempted / row.total) * 100))}%`
                        : '0%',
                  }}
                />
              </span>
              <span className="qi-breakdown-note">
                {row.marksAvailable > 0
                  ? `${row.marksObtained} of ${row.marksAvailable} marks from objective questions`
                  : 'No marks recorded for these questions'}
              </span>
            </li>
          ))}
        </ul>
      )}
      <p className="muted-small qi-dist-note">{note}</p>
    </div>
  );
}

export default function QuestionIntelligence() {
  const { state } = useStore();
  const subjects = useMemo(
    () => state.subjects.filter((subject) => subject.source === 'syllabus'),
    [state.subjects]
  );

  const [subjectId, setSubjectId] = useState('');
  const [tab, setTab] = useState<TabId>('bank');
  const [refreshKey, setRefreshKey] = useState(0);

  const [questions, setQuestions] = useState<QuestionBankEntry[]>([]);
  const [bankLoading, setBankLoading] = useState(false);
  const [bankError, setBankError] = useState('');
  const [queryText, setQueryText] = useState('');
  const [unitFilter, setUnitFilter] = useState('all');
  const [topicFilter, setTopicFilter] = useState('all');
  const [marksFilter, setMarksFilter] = useState('all');
  const [difficultyFilter, setDifficultyFilter] = useState('all');
  const [sourceFilter, setSourceFilter] = useState('all');
  const [reviewFilter, setReviewFilter] = useState('all');

  const [sets, setSets] = useState<PracticeSet[]>([]);
  const [sessions, setSessions] = useState<PracticeSessionInfo[]>([]);
  const [evidence, setEvidence] = useState<PyqEvidence | null>(null);
  const [loadError, setLoadError] = useState('');
  const [loading, setLoading] = useState(true);
  const [notice, setNotice] = useState('');

  const [editingId, setEditingId] = useState<string | null>(null);
  const [editText, setEditText] = useState('');
  const [editMarks, setEditMarks] = useState('');
  const [editDifficulty, setEditDifficulty] = useState<QuestionDifficulty>('medium');
  const [editError, setEditError] = useState('');
  const [savingEdit, setSavingEdit] = useState(false);
  const [confirmQuestion, setConfirmQuestion] = useState<string | null>(null);

  const [genUnit, setGenUnit] = useState('all');
  const [genTopic, setGenTopic] = useState('all');
  const [genMarks, setGenMarks] = useState('8');
  const [genDifficulty, setGenDifficulty] = useState<QuestionDifficulty>('medium');
  const [genCount, setGenCount] = useState('5');
  const [genType, setGenType] = useState<QuestionType>('descriptive');
  const [genMaterial, setGenMaterial] = useState(true);
  const [genPyq, setGenPyq] = useState(true);
  const [generating, setGenerating] = useState(false);
  const [generationError, setGenerationError] = useState('');
  const [preview, setPreview] = useState<GeneratedQuestions | null>(null);
  const [keepPreview, setKeepPreview] = useState<Set<number>>(new Set());
  const [savingPreview, setSavingPreview] = useState(false);

  const [setTitle, setSetTitle] = useState('');
  const [setUnit, setSetUnit] = useState('all');
  const [setTopic, setSetTopic] = useState('all');
  const [setMarks, setSetMarks] = useState('all');
  const [setDifficulty, setSetDifficulty] = useState('all');
  const [setQuery, setSetQuery] = useState('');
  const [setCount, setSetCount] = useState('10');
  const [includeManual, setIncludeManual] = useState(true);
  const [includeGenerated, setIncludeGenerated] = useState(true);
  const [includePyq, setIncludePyq] = useState(true);
  const [includePyqQuestions, setIncludePyqQuestions] = useState(true);
  const [candidates, setCandidates] = useState<QuestionBankEntry[]>([]);
  const [pickedIds, setPickedIds] = useState<string[]>([]);
  const [pyqPick, setPyqPick] = useState<string[]>([]);
  const [finding, setFinding] = useState(false);
  const [setError, setSetError] = useState('');
  const [savingSet, setSavingSet] = useState(false);
  const [editingSet, setEditingSet] = useState<PracticeSet | null>(null);
  const [confirmSet, setConfirmSet] = useState<string | null>(null);
  const [setBusy, setSetBusy] = useState('');

  const [activeSession, setActiveSession] = useState<PracticeSession | null>(null);
  const [activeIndex, setActiveIndex] = useState(0);
  const [answerText, setAnswerText] = useState('');
  const [selectedOption, setSelectedOption] = useState('');
  const [markedForReview, setMarkedForReview] = useState(false);
  const [savingAnswer, setSavingAnswer] = useState(false);
  const [practiceError, setPracticeError] = useState('');
  const [saveNote, setSaveNote] = useState('');
  const [confirmSubmit, setConfirmSubmit] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [resumingId, setResumingId] = useState('');

  const [results, setResults] = useState<PracticeResults | null>(null);
  const [resultsSessionId, setResultsSessionId] = useState('');
  const [resultsError, setResultsError] = useState('');

  const subject = subjects.find((item) => item.id === subjectId);
  const units = subject?.units ?? [];
  const filterTopics = useMemo(
    () =>
      unitFilter === 'all'
        ? units.flatMap((unit) => unit.topics)
        : units.find((unit) => unit.id === unitFilter)?.topics ?? [],
    [units, unitFilter]
  );
  const setFilterTopics = useMemo(
    () =>
      setUnit === 'all'
        ? units.flatMap((unit) => unit.topics)
        : units.find((unit) => unit.id === setUnit)?.topics ?? [],
    [units, setUnit]
  );
  const genTopics = useMemo(
    () =>
      genUnit === 'all'
        ? units.flatMap((unit) => unit.topics)
        : units.find((unit) => unit.id === genUnit)?.topics ?? [],
    [units, genUnit]
  );

  useEffect(() => {
    if (!subjects.length) {
      if (subjectId) setSubjectId('');
      return;
    }
    if (!subjects.some((item) => item.id === subjectId)) {
      setSubjectId(subjects[0].id);
    }
  }, [subjects, subjectId]);

  useEffect(() => {
    setUnitFilter('all');
    setTopicFilter('all');
    setMarksFilter('all');
    setDifficultyFilter('all');
    setSourceFilter('all');
    setReviewFilter('all');
    setQueryText('');
    setEditingId(null);
    setNotice('');
    setPreview(null);
    setResults(null);
    setActiveSession(null);
    setEditingSet(null);
    setCandidates([]);
    setPickedIds([]);
    setPyqPick([]);
    setSetError('');
    setGenerationError('');
    setBankError('');
  }, [subjectId]);

  useEffect(() => {
    if (!subjectId) {
      setQuestions([]);
      setBankLoading(false);
      return;
    }
    let alive = true;
    setBankLoading(true);
    const timer = window.setTimeout(
      () => {
        api
          .listQuestions({
            subjectId,
            unitId: unitFilter === 'all' ? undefined : unitFilter,
            topicId: topicFilter === 'all' ? undefined : topicFilter,
            marks: marksFilter === 'all' ? undefined : Number(marksFilter),
            difficulty:
              difficultyFilter === 'all'
                ? undefined
                : (difficultyFilter as QuestionDifficulty),
            source: sourceFilter === 'all' ? undefined : (sourceFilter as QuestionSource),
            review: reviewFilter === 'all' ? undefined : (reviewFilter as QuestionReviewStatus),
            query: queryText,
          })
          .then((list) => {
            if (!alive) return;
            setQuestions(list);
            setBankError('');
          })
          .catch((error: unknown) => {
            if (!alive) return;
            setBankError(errorMessage(error, 'The question bank could not be loaded.'));
          })
          .finally(() => {
            if (!alive) return;
            setBankLoading(false);
          });
      },
      queryText.trim() ? 300 : 0
    );
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
  }, [
    subjectId,
    unitFilter,
    topicFilter,
    marksFilter,
    difficultyFilter,
    sourceFilter,
    reviewFilter,
    queryText,
    refreshKey,
  ]);

  useEffect(() => {
    if (!subjectId) {
      setSets([]);
      setSessions([]);
      setEvidence(null);
      setLoading(false);
      return;
    }
    let alive = true;
    setLoading(true);
    Promise.all([
      api.listPracticeSets(subjectId),
      api.listPracticeSessions(subjectId),
      api.questionsPyqEvidence({ subjectId }),
    ])
      .then(([setList, sessionList, evidencePayload]) => {
        if (!alive) return;
        setSets(setList);
        setSessions(sessionList);
        setEvidence(evidencePayload);
        setLoadError('');
      })
      .catch((error: unknown) => {
        if (!alive) return;
        setLoadError(errorMessage(error, 'The practice library could not be loaded.'));
      })
      .finally(() => {
        if (!alive) return;
        setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [subjectId, refreshKey]);

  useEffect(() => {
    const item = activeSession?.questions[activeIndex];
    const answer = activeSession?.answers.find((entry) => entry.itemId === item?.id);
    setAnswerText(answer?.answer ?? '');
    setSelectedOption(answer?.selectedOption ?? '');
    setMarkedForReview(answer?.markedForReview ?? false);
  }, [activeSession, activeIndex]);

  const refresh = useCallback(() => {
    setRefreshKey((value) => value + 1);
  }, []);

  const startEdit = (question: QuestionBankEntry) => {
    if (!question.id) return;
    setEditingId(question.id);
    setEditText(question.text);
    setEditMarks(question.marks === null ? '' : String(question.marks));
    setEditDifficulty(question.difficulty);
    setEditError('');
    setNotice('');
  };

  const saveEdit = async (question: QuestionBankEntry) => {
    if (!question.id) return;
    const text = editText.trim();
    if (text.length < 20) {
      setEditError('The question text needs at least 20 characters.');
      return;
    }
    let marks: number | null = null;
    if (editMarks.trim()) {
      const parsed = Number(editMarks);
      if (!Number.isInteger(parsed) || parsed < 1 || parsed > 100) {
        setEditError('Marks must be a whole number between 1 and 100, or left empty.');
        return;
      }
      marks = parsed;
    }
    setSavingEdit(true);
    setEditError('');
    try {
      const updated = await api.updateQuestion(question.id, {
        text,
        marks,
        difficulty: editDifficulty,
      });
      setQuestions((current) =>
        current.map((item) => (item.id === updated.id ? updated : item))
      );
      setEditingId(null);
      setNotice('Question updated. Practice sessions keep their own saved copy.');
    } catch (error) {
      setEditError(errorMessage(error, 'The question could not be updated.'));
    } finally {
      setSavingEdit(false);
    }
  };

  const reviewQuestion = async (question: QuestionBankEntry, status: QuestionReviewStatus) => {
    if (!question.id) return;
    try {
      const updated = await api.updateQuestion(question.id, { reviewStatus: status });
      setQuestions((current) =>
        current.map((item) => (item.id === updated.id ? updated : item))
      );
      setNotice(
        status === 'approved'
          ? 'Question approved for practice sets.'
          : 'Question discarded. It stays visible under the discarded filter.'
      );
    } catch (error) {
      setBankError(errorMessage(error, 'The review could not be saved.'));
    }
  };

  const removeQuestion = async (question: QuestionBankEntry) => {
    if (!question.id) return;
    try {
      const removed = await api.deleteQuestion(question.id);
      setQuestions((current) => current.filter((item) => item.id !== question.id));
      setConfirmQuestion(null);
      setNotice(
        removed.pyqPreserved
          ? 'Question removed from the bank. The source previous year question was not deleted.'
          : 'Question removed from the question bank.'
      );
      refresh();
    } catch (error) {
      setBankError(errorMessage(error, 'The question could not be removed.'));
    }
  };

  const generate = async () => {
    if (!subjectId) return;
    const count = Number(genCount);
    if (!Number.isInteger(count) || count < 1 || count > 20) {
      setGenerationError('The number of questions must be between 1 and 20.');
      return;
    }
    setGenerating(true);
    setGenerationError('');
    setPreview(null);
    setNotice('');
    try {
      const payload = await api.generateQuestions({
        subjectId,
        unitId: genUnit === 'all' ? undefined : genUnit,
        topicId: genTopic === 'all' ? undefined : genTopic,
        marks: Number(genMarks),
        difficulty: genDifficulty,
        count,
        questionType: genType,
        includeMaterial: genMaterial,
        includePyq: genPyq,
        save: false,
      });
      setPreview(payload);
      setKeepPreview(new Set(payload.questions.map((_, index) => index)));
    } catch (error) {
      setGenerationError(
        errorMessage(error, 'The questions could not be generated. Try again.')
      );
    } finally {
      setGenerating(false);
    }
  };

  const savePreview = async () => {
    if (!preview) return;
    const chosen = preview.questions.filter((_, index) => keepPreview.has(index));
    if (!chosen.length) {
      setGenerationError('Keep at least one generated question, or discard the preview.');
      return;
    }
    setSavingPreview(true);
    setGenerationError('');
    let saved = 0;
    let failed = 0;
    let lastError = '';
    for (const question of chosen) {
      try {
        await api.createQuestion({
          subjectId,
          unitId: question.unitId,
          topicId: question.topicId,
          text: question.text,
          marks: question.marks,
          difficulty: question.difficulty,
          questionType: question.questionType,
          source: 'ai_generated',
          explanation: question.explanation,
          options: question.options,
          correctOption: question.correctOption,
        });
        saved += 1;
      } catch (error) {
        failed += 1;
        lastError = errorMessage(error, 'A generated question could not be saved.');
      }
    }
    setSavingPreview(false);
    if (saved > 0) {
      setPreview(null);
      setKeepPreview(new Set());
      refresh();
      setNotice(
        `${saved} generated question(s) saved for review. Approve the useful ones in the question bank.`
      );
    }
    if (failed > 0) {
      setGenerationError(
        `${saved} saved, ${failed} could not be saved. ${lastError}`
      );
    }
  };

  const togglePreview = (index: number) => {
    setKeepPreview((current) => {
      const next = new Set(current);
      if (next.has(index)) next.delete(index);
      else next.add(index);
      return next;
    });
  };

  const findCandidates = async () => {
    if (!subjectId) return;
    const count = Number(setCount);
    if (!Number.isInteger(count) || count < 1 || count > 100) {
      setSetError('The number of questions must be between 1 and 100.');
      return;
    }
    const sources: QuestionSource[] = [];
    if (includeManual) sources.push('manual');
    if (includeGenerated) sources.push('ai_generated');
    if (includePyq) sources.push('pyq');
    if (!sources.length) {
      setSetError('Include at least one question source.');
      return;
    }
    setFinding(true);
    setSetError('');
    try {
      const list = await api.listQuestions({
        subjectId,
        unitId: setUnit === 'all' ? undefined : setUnit,
        topicId: setTopic === 'all' ? undefined : setTopic,
        marks: setMarks === 'all' ? undefined : Number(setMarks),
        difficulty: setDifficulty === 'all' ? undefined : (setDifficulty as QuestionDifficulty),
        source: sources.length === 1 ? sources[0] : undefined,
        query: setQuery,
      });
      const filtered = list
        .filter((item) => item.id && item.reviewStatus !== 'rejected')
        .filter((item) => sources.includes(item.source))
        .slice(0, 60);
      setCandidates(filtered);
      setPickedIds(
        filtered
          .slice(0, count)
          .map((item) => item.id)
          .filter((id): id is string => Boolean(id))
      );
      if (!filtered.length) {
        setSetError(
          'No questions match these filters. Add questions to the bank, or widen the filters.'
        );
      }
    } catch (error) {
      setSetError(errorMessage(error, 'The matching questions could not be loaded.'));
    } finally {
      setFinding(false);
    }
  };

  const togglePicked = (questionId: string) => {
    setPickedIds((current) =>
      current.includes(questionId)
        ? current.filter((id) => id !== questionId)
        : [...current, questionId]
    );
  };

  const togglePyqPick = (questionId: string) => {
    setPyqPick((current) =>
      current.includes(questionId)
        ? current.filter((id) => id !== questionId)
        : [...current, questionId]
    );
  };

  const configFromBuilder = (): PracticeSetConfig => ({
    unitIds: setUnit === 'all' ? [] : [setUnit],
    topicIds: setTopic === 'all' ? [] : [setTopic],
    marks: setMarks === 'all' ? [] : [Number(setMarks)],
    difficulties:
      setDifficulty === 'all' ? [] : [setDifficulty as QuestionDifficulty],
    count: Number(setCount) || 10,
    includePyq,
    includeGenerated,
    includeManual,
    query: setQuery.trim(),
  });

  const saveSet = async () => {
    if (!subjectId) return;
    if (!pickedIds.length && !pyqPick.length) {
      setSetError('Choose at least one question or previous year question for the set.');
      return;
    }
    const title = setTitle.trim();
    if (title.length > 180) {
      setSetError('The set name is too long.');
      return;
    }
    setSavingSet(true);
    setSetError('');
    try {
      if (editingSet) {
        const updated = await api.updatePracticeSet(editingSet.id, {
          title: title || undefined,
          questionIds: pickedIds,
          config: configFromBuilder(),
        });
        setSets((current) =>
          current.map((item) => (item.id === updated.id ? updated : item))
        );
        setNotice(`“${updated.title}” was updated.`);
      } else {
        const created = await api.createPracticeSet({
          subjectId,
          title: title || undefined,
          questionIds: pickedIds,
          pyqQuestionIds: pyqPick,
          config: configFromBuilder(),
        });
        setSets((current) => [created, ...current]);
        setNotice(
          `“${created.title}” saved with ${created.questionCount} question(s).`
        );
      }
      setEditingSet(null);
      setSetTitle('');
      setCandidates([]);
      setPickedIds([]);
      setPyqPick([]);
      setSetQuery('');
      setSetMarks('all');
      setSetDifficulty('all');
      refresh();
    } catch (error) {
      setSetError(errorMessage(error, 'The practice set could not be saved.'));
    } finally {
      setSavingSet(false);
    }
  };

  const editSet = (set: PracticeSet) => {
    setEditingSet(set);
    setSetTitle(set.title);
    setSetUnit(set.config.unitIds[0] ?? 'all');
    setSetTopic(set.config.topicIds[0] ?? 'all');
    setSetMarks(set.config.marks.length ? String(set.config.marks[0]) : 'all');
    setSetDifficulty(set.config.difficulties[0] ?? 'all');
    setSetCount(String(set.config.count || set.questionCount || 10));
    setIncludePyq(set.config.includePyq);
    setIncludeGenerated(set.config.includeGenerated);
    setIncludeManual(set.config.includeManual);
    setSetQuery(set.config.query ?? '');
    setCandidates([]);
    setPickedIds(set.items.map((item) => item.questionId));
    setPyqPick([]);
    setSetError('');
    setTab('sets');
  };

  const deleteSet = async (set: PracticeSet) => {
    setSetBusy(set.id);
    setSetError('');
    try {
      const response = await api.deletePracticeSet(set.id);
      setSets((current) => current.filter((item) => item.id !== set.id));
      setConfirmSet(null);
      if (editingSet?.id === set.id) setEditingSet(null);
      if (activeSession?.session.setId === set.id) {
        setActiveSession(null);
      }
      setNotice(response.message);
      refresh();
    } catch (error) {
      setSetError(errorMessage(error, 'The practice set could not be deleted.'));
    } finally {
      setSetBusy('');
    }
  };

  const openSession = async (sessionId: string) => {
    setResumingId(sessionId);
    setPracticeError('');
    setSaveNote('');
    try {
      const payload = await api.getPracticeSession(sessionId);
      setActiveSession(payload);
      setActiveIndex(0);
      setConfirmSubmit(false);
      setTab('practice');
      setNotice(
        payload.session.status === 'submitted'
          ? 'This session was already submitted. Open its results in Performance.'
          : `Resumed “${payload.session.title}”.`
      );
    } catch (error) {
      setPracticeError(errorMessage(error, 'That practice session could not be opened.'));
    } finally {
      setResumingId('');
    }
  };

  const startSet = async (set: PracticeSet) => {
    setSetBusy(set.id);
    setSetError('');
    setPracticeError('');
    try {
      const payload = await api.startPracticeSession(set.id);
      setActiveSession(payload);
      setActiveIndex(0);
      setConfirmSubmit(false);
      setTab('practice');
      setNotice(`Started “${payload.session.title}”.`);
    } catch (error) {
      setPracticeError(errorMessage(error, 'The practice session could not be started.'));
    } finally {
      setSetBusy('');
    }
  };

  const saveAnswer = async (nextIndex?: number): Promise<boolean> => {
    if (!activeSession) return false;
    const item = activeSession.questions[activeIndex];
    if (!item) return false;
    setSavingAnswer(true);
    setSaveNote('');
    setPracticeError('');
    try {
      const updated = await api.savePracticeAnswer(activeSession.session.id, {
        itemId: item.id,
        answer: answerText,
        selectedOption,
        markedForReview,
      });
      setActiveSession(updated);
      setSaveNote('Answer saved.');
      if (nextIndex !== undefined) setActiveIndex(nextIndex);
      return true;
    } catch (error) {
      setPracticeError(errorMessage(error, 'The answer could not be saved.'));
      return false;
    } finally {
      setSavingAnswer(false);
    }
  };

  const moveTo = async (index: number) => {
    if (!activeSession) return;
    if (index < 0 || index >= activeSession.questions.length) return;
    const item = activeSession.questions[activeIndex];
    const saved = activeSession.answers.find((entry) => entry.itemId === item?.id);
    const dirty = saved
      ? saved.answer !== answerText ||
        saved.selectedOption !== selectedOption ||
        saved.markedForReview !== markedForReview
      : Boolean(answerText.trim() || selectedOption || markedForReview);
    if (dirty) {
      await saveAnswer(index);
    } else {
      setActiveIndex(index);
    }
  };

  const submitSession = async () => {
    if (!activeSession) return;
    setSubmitting(true);
    setPracticeError('');
    try {
      const payload = await api.submitPracticeSession(activeSession.session.id);
      setResults(payload);
      setResultsSessionId(payload.sessionId);
      setActiveSession(null);
      setConfirmSubmit(false);
      setTab('performance');
      setNotice('Practice submitted. Objective marks are shown in Performance.');
      refresh();
    } catch (error) {
      setPracticeError(errorMessage(error, 'The practice session could not be submitted.'));
    } finally {
      setSubmitting(false);
    }
  };

  const loadResults = async (sessionId: string) => {
    setResultsError('');
    setResultsSessionId(sessionId);
    try {
      const payload = await api.practiceResults(sessionId);
      setResults(payload);
      setTab('performance');
    } catch (error) {
      setResultsError(errorMessage(error, 'The results could not be loaded.'));
    }
  };

  const storedAnswer = activeSession?.answers.find(
    (entry) => entry.itemId === activeSession.questions[activeIndex]?.id
  );
  const currentQuestion = activeSession?.questions[activeIndex];
  const currentOptions = currentQuestion?.options ?? [];
  const answeredCount = activeSession?.session.answeredCount ?? 0;
  const questionCount = activeSession?.session.questionCount ?? 0;
  const inProgressSessions = sessions.filter((item) => item.status === 'in_progress');
  const submittedSessions = sessions.filter((item) => item.status === 'submitted');
  const unitOptions = units.map((unit) => ({
    id: unit.id,
    label: unit.number ? `Unit ${unit.number} · ${unit.title}` : unit.title,
  }));

  const bankFiltersActive =
    unitFilter !== 'all' ||
    topicFilter !== 'all' ||
    marksFilter !== 'all' ||
    difficultyFilter !== 'all' ||
    sourceFilter !== 'all' ||
    reviewFilter !== 'all' ||
    queryText.trim().length > 0;

  return (
    <div className="page">
      <header className="page-head">
        <p className="eyebrow">Question bank and practice engine</p>
        <div className="head-row">
          <div>
            <h1 className="display">Question Intelligence</h1>
            <p className="page-sub">
              Build questions from your syllabus and your own study materials, then
              practise them with honest scoring. Extracted previous year questions
              stay separate from generated practice.
            </p>
          </div>
          <div className="qi-head-actions">
            <Link className="btn ghost" to="/pyq">
              Open PYQ Intelligence
            </Link>
            <Link className="btn ghost" to="/subjects/manage">
              Manage subjects
            </Link>
          </div>
        </div>
      </header>

      <section className="panel panel-pad qi-scope">
        {subjects.length === 0 ? (
          <p className="empty-note">
            Question Intelligence works inside a subject created from its syllabus.{' '}
            <Link className="text-link" to="/subjects/new">
              Add a subject
            </Link>{' '}
            first. Subject management is in the sidebar.
          </p>
        ) : (
          <>
            <label className="field qi-scope-field">
              <span className="label">Subject</span>
              <select
                className="input select"
                value={subjectId}
                onChange={(event) => setSubjectId(event.target.value)}
              >
                {subjects.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.code ? `${item.code} · ${item.name}` : item.name}
                  </option>
                ))}
              </select>
            </label>
            <div className="qi-scope-meta">
              <span>{loading ? 'Loading practice library' : `${sets.length} practice set(s)`}</span>
              <span>{questions.length} matching question(s)</span>
              {evidence ? (
                <span>
                  {evidence.papersUploaded} PYQ paper(s) · {evidence.papersAnalysed} analysed
                </span>
              ) : (
                <span>No PYQ evidence loaded</span>
              )}
            </div>
          </>
        )}
      </section>

      {loadError ? (
        <div className="panel panel-pad qi-notice">
          <p className="form-error">{loadError}</p>
          <button type="button" className="btn ghost sm" onClick={refresh}>
            Try again
          </button>
        </div>
      ) : null}

      {notice ? <p className="save-notice qi-notice-inline">{notice}</p> : null}

      <div className="qi-tabs" role="tablist" aria-label="Question intelligence sections">
        {TABS.map((item) => (
          <button
            key={item.id}
            type="button"
            role="tab"
            aria-selected={tab === item.id}
            className={`qi-tab ${tab === item.id ? 'on' : ''}`}
            onClick={() => setTab(item.id)}
          >
            {item.label}
          </button>
        ))}
      </div>

      {tab === 'bank' ? (
        <section className="qi-section">
          <div className="panel panel-pad qi-toolbar">
            <div className="qi-filters">
              <label className="field">
                <span className="label">Search</span>
                <input
                  className="input"
                  value={queryText}
                  onChange={(event) => setQueryText(event.target.value)}
                  placeholder="Search question text and topics"
                />
              </label>
              <label className="field">
                <span className="label">Unit</span>
                <select
                  className="input select"
                  value={unitFilter}
                  onChange={(event) => {
                    setUnitFilter(event.target.value);
                    setTopicFilter('all');
                  }}
                >
                  <option value="all">All units</option>
                  {unitOptions.map((unit) => (
                    <option key={unit.id} value={unit.id}>
                      {unit.label}
                    </option>
                  ))}
                </select>
              </label>
              <label className="field">
                <span className="label">Topic</span>
                <select
                  className="input select"
                  value={topicFilter}
                  onChange={(event) => setTopicFilter(event.target.value)}
                >
                  <option value="all">All topics</option>
                  {filterTopics.map((topic) => (
                    <option key={topic.id} value={topic.id}>
                      {topic.title}
                    </option>
                  ))}
                </select>
              </label>
              <label className="field">
                <span className="label">Marks</span>
                <select
                  className="input select"
                  value={marksFilter}
                  onChange={(event) => setMarksFilter(event.target.value)}
                >
                  <option value="all">All marks</option>
                  {MARK_CHOICES.map((marks) => (
                    <option key={marks} value={String(marks)}>
                      {marks} marks
                    </option>
                  ))}
                </select>
              </label>
              <label className="field">
                <span className="label">Difficulty</span>
                <select
                  className="input select"
                  value={difficultyFilter}
                  onChange={(event) => setDifficultyFilter(event.target.value)}
                >
                  <option value="all">All levels</option>
                  {Object.entries(DIFFICULTY_LABELS).map(([id, label]) => (
                    <option key={id} value={id}>
                      {label}
                    </option>
                  ))}
                </select>
              </label>
              <label className="field">
                <span className="label">Source</span>
                <select
                  className="input select"
                  value={sourceFilter}
                  onChange={(event) => setSourceFilter(event.target.value)}
                >
                  <option value="all">All sources</option>
                  {Object.entries(SOURCE_LABELS).map(([id, label]) => (
                    <option key={id} value={id}>
                      {label}
                    </option>
                  ))}
                </select>
              </label>
              <label className="field">
                <span className="label">Review</span>
                <select
                  className="input select"
                  value={reviewFilter}
                  onChange={(event) => setReviewFilter(event.target.value)}
                >
                  <option value="all">Everything</option>
                  <option value="pending">Awaiting review</option>
                  <option value="approved">Approved</option>
                  <option value="rejected">Discarded</option>
                </select>
              </label>
            </div>
            <div className="qi-toolbar-line">
              <p className="muted-small">
                {questions.length} {questions.length === 1 ? 'question' : 'questions'}
                {bankLoading ? ' · updating' : ''}
              </p>
              {bankFiltersActive ? (
                <button
                  type="button"
                  className="text-btn"
                  onClick={() => {
                    setQueryText('');
                    setUnitFilter('all');
                    setTopicFilter('all');
                    setMarksFilter('all');
                    setDifficultyFilter('all');
                    setSourceFilter('all');
                    setReviewFilter('all');
                  }}
                >
                  Clear filters
                </button>
              ) : null}
            </div>
          </div>

          {bankError ? (
            <div className="panel panel-pad qi-notice">
              <p className="form-error">{bankError}</p>
            </div>
          ) : null}

          {!bankLoading && !bankError && questions.length === 0 ? (
            <div className="panel panel-pad">
              <EmptyNote>
                {bankFiltersActive
                  ? 'No questions match these filters. Clear them, or add a question in the Generate tab.'
                  : 'This subject has no questions yet. Generate practical questions from the syllabus, or add one by hand below.'}
              </EmptyNote>
            </div>
          ) : null}

          {questions.map((entry) => (
            <article className="panel qi-card" key={entry.id ?? entry.text}>
              <div className="qi-card-head">
                <div className="qi-badges">
                  <span className={`qi-badge source-${entry.source}`}>
                    {SOURCE_LABELS[entry.source]}
                  </span>
                  <span className={`qi-badge difficulty-${entry.difficulty}`}>
                    {DIFFICULTY_LABELS[entry.difficulty]}
                  </span>
                  <span className="qi-badge marks">{marksText(entry.marks)}</span>
                  <span className={`qi-badge review-${entry.reviewStatus}`}>
                    {REVIEW_LABELS[entry.reviewStatus]}
                  </span>
                </div>
                <span className="muted-small">{TYPE_LABELS[entry.questionType]}</span>
              </div>

              <p className="qi-card-text">{entry.text}</p>

              <p className="qi-card-meta">
                <span>{scopeLabel(entry)}</span>
                {entry.topicName ? <span>{entry.topicName}</span> : null}
                <span>{sourceDetail(entry)}</span>
                <span>Added {formatStamp(entry.createdAt)}</span>
              </p>

              {entry.explanation ? (
                <p className="qi-card-note">{entry.explanation}</p>
              ) : null}

              <div className="qi-card-actions">
                <button type="button" className="btn ghost sm" onClick={() => startEdit(entry)}>
                  Edit
                </button>
                {entry.reviewStatus !== 'approved' ? (
                  <button
                    type="button"
                    className="btn ghost sm"
                    onClick={() => void reviewQuestion(entry, 'approved')}
                  >
                    Keep for practice
                  </button>
                ) : null}
                {entry.reviewStatus !== 'rejected' ? (
                  <button
                    type="button"
                    className="btn ghost sm"
                    onClick={() => void reviewQuestion(entry, 'rejected')}
                  >
                    Discard
                  </button>
                ) : (
                  <button
                    type="button"
                    className="btn ghost sm"
                    onClick={() => void reviewQuestion(entry, 'approved')}
                  >
                    Restore
                  </button>
                )}
                <button
                  type="button"
                  className="btn ghost sm qi-delete"
                  onClick={() => {
                    setConfirmQuestion(entry.id);
                    setBankError('');
                  }}
                >
                  Remove
                </button>
              </div>

              {confirmQuestion === entry.id ? (
                <div className="qi-confirm">
                  <p>
                    Remove this question from the bank? Practice sets that already
                    contain it lose the question. A source previous year question is
                    never deleted.
                  </p>
                  <div className="qi-confirm-actions">
                    <button
                      type="button"
                      className="btn ghost sm"
                      onClick={() => setConfirmQuestion(null)}
                    >
                      Keep question
                    </button>
                    <button
                      type="button"
                      className="btn primary sm"
                      onClick={() => void removeQuestion(entry)}
                    >
                      Remove question
                    </button>
                  </div>
                </div>
              ) : null}

              {editingId === entry.id ? (
                <form
                  className="qi-edit"
                  noValidate
                  onSubmit={(event) => {
                    event.preventDefault();
                    void saveEdit(entry);
                  }}
                >
                  <label className="field">
                    <span className="label">Question text</span>
                    <textarea
                      className="input"
                      rows={3}
                      value={editText}
                      onChange={(event) => {
                        setEditText(event.target.value);
                        setEditError('');
                      }}
                      autoFocus
                    />
                  </label>
                  <div className="qi-edit-grid">
                    <label className="field">
                      <span className="label">Marks</span>
                      <input
                        className="input"
                        type="number"
                        min={1}
                        max={100}
                        value={editMarks}
                        onChange={(event) => {
                          setEditMarks(event.target.value);
                          setEditError('');
                        }}
                        placeholder="Marks not set"
                      />
                    </label>
                    <label className="field">
                      <span className="label">Difficulty</span>
                      <select
                        className="input select"
                        value={editDifficulty}
                        onChange={(event) =>
                          setEditDifficulty(event.target.value as QuestionDifficulty)
                        }
                      >
                        {Object.entries(DIFFICULTY_LABELS).map(([id, label]) => (
                          <option key={id} value={id}>
                            {label}
                          </option>
                        ))}
                      </select>
                    </label>
                  </div>
                  {editError ? <p className="form-error">{editError}</p> : null}
                  <div className="qi-edit-actions">
                    <button
                      type="button"
                      className="btn ghost sm"
                      onClick={() => setEditingId(null)}
                      disabled={savingEdit}
                    >
                      Cancel
                    </button>
                    <button type="submit" className="btn primary sm" disabled={savingEdit}>
                      {savingEdit ? 'Saving' : 'Save correction'}
                    </button>
                  </div>
                </form>
              ) : null}
            </article>
          ))}
        </section>
      ) : null}

      {tab === 'generate' ? (
        <section className="qi-section">
          <div className="panel panel-pad">
            <p className="label">Generate practice questions</p>
            <h2 className="qi-panel-title">Built from your syllabus</h2>
            <p className="muted-small qi-panel-note">
              The uploaded syllabus decides the scope. Study materials and previous
              year questions only add context when they actually match the chosen
              topics. Every generated question is labelled and awaits your review.
            </p>

            <div className="qi-generate-grid">
              <label className="field">
                <span className="label">Unit</span>
                <select
                  className="input select"
                  value={genUnit}
                  onChange={(event) => {
                    setGenUnit(event.target.value);
                    setGenTopic('all');
                  }}
                >
                  <option value="all">Whole subject</option>
                  {unitOptions.map((unit) => (
                    <option key={unit.id} value={unit.id}>
                      {unit.label}
                    </option>
                  ))}
                </select>
              </label>
              <label className="field">
                <span className="label">Topic</span>
                <select
                  className="input select"
                  value={genTopic}
                  onChange={(event) => setGenTopic(event.target.value)}
                >
                  <option value="all">Every topic in scope</option>
                  {genTopics.map((topic) => (
                    <option key={topic.id} value={topic.id}>
                      {topic.title}
                    </option>
                  ))}
                </select>
              </label>
              <label className="field">
                <span className="label">Marks</span>
                <select
                  className="input select"
                  value={genMarks}
                  onChange={(event) => setGenMarks(event.target.value)}
                >
                  {MARK_CHOICES.map((marks) => (
                    <option key={marks} value={String(marks)}>
                      {marks} marks
                    </option>
                  ))}
                </select>
              </label>
              <label className="field">
                <span className="label">Difficulty</span>
                <select
                  className="input select"
                  value={genDifficulty}
                  onChange={(event) =>
                    setGenDifficulty(event.target.value as QuestionDifficulty)
                  }
                >
                  {Object.entries(DIFFICULTY_LABELS).map(([id, label]) => (
                    <option key={id} value={id}>
                      {label}
                    </option>
                  ))}
                </select>
              </label>
              <label className="field">
                <span className="label">How many</span>
                <input
                  className="input"
                  type="number"
                  min={1}
                  max={20}
                  value={genCount}
                  onChange={(event) => setGenCount(event.target.value)}
                />
              </label>
              <label className="field">
                <span className="label">Question type</span>
                <select
                  className="input select"
                  value={genType}
                  onChange={(event) => setGenType(event.target.value as QuestionType)}
                >
                  {Object.entries(TYPE_LABELS).map(([id, label]) => (
                    <option key={id} value={id}>
                      {label}
                    </option>
                  ))}
                </select>
              </label>
            </div>

            <div className="qi-toggle-row">
              <label className="qi-toggle">
                <input
                  type="checkbox"
                  checked={genMaterial}
                  onChange={(event) => setGenMaterial(event.target.checked)}
                />
                <span>Use relevant study material</span>
              </label>
              <label className="qi-toggle">
                <input
                  type="checkbox"
                  checked={genPyq}
                  onChange={(event) => setGenPyq(event.target.checked)}
                />
                <span>Use previous year examples</span>
              </label>
            </div>

            {evidence ? (
              <p className="muted-small qi-panel-note">
                Historical evidence for {subject?.name}: {evidence.questionCount}{' '}
                question(s) across {evidence.paperCount} paper(s)
                {evidence.repeatedCount > 0
                  ? `, ${evidence.repeatedCount} repeated at least once`
                  : ', no repeats found'}
                .
              </p>
            ) : null}

            {generating ? (
              <div className="qi-generating">
                <Bar value={65} />
                <p className="process-note">
                  Writing questions for {scopeLabelLabel(genUnit, unitOptions)} with{' '}
                  {genMarks} marks each.
                </p>
              </div>
            ) : null}

            {generationError ? <p className="form-error">{generationError}</p> : null}

            <button
              type="button"
              className="btn primary qi-generate-btn"
              onClick={() => void generate()}
              disabled={generating || !subjectId}
            >
              {generating ? 'Generating questions' : 'Generate questions'}
            </button>

            <p className="fine-print">
              These questions are AI-generated practice, not past paper questions and
              not examination predictions.
            </p>
          </div>

          {preview ? (
            <div className="panel panel-pad qi-preview">
              <div className="qi-preview-head">
                <div>
                  <p className="label">Review before saving</p>
                  <h2 className="qi-panel-title">{preview.title}</h2>
                </div>
                <span className="muted-small">
                  {preview.generated} of {preview.requested} ready
                </span>
              </div>

              {preview.warnings.map((warning) => (
                <p className="qi-warning" key={warning}>
                  {warning}
                </p>
              ))}

              <div className="qi-preview-meta">
                <span>
                  {preview.materialChars > 0
                    ? `${preview.materialChars} characters of study material used`
                    : 'No study material matched'}
                </span>
                <span>
                  {preview.pyqExamples > 0
                    ? `${preview.pyqExamples} previous year example(s) used as context`
                    : 'No previous year examples matched'}
                </span>
                <span>{preview.skipped} skipped</span>
              </div>

              <ul className="qi-preview-list">
                {preview.questions.map((question, index) => (
                  <li key={`${index}-${question.text.slice(0, 20)}`}>
                    <label className="qi-preview-pick">
                      <input
                        type="checkbox"
                        checked={keepPreview.has(index)}
                        onChange={() => togglePreview(index)}
                      />
                      <span>Save this question</span>
                    </label>
                    <div className="qi-preview-text">
                      <p>{question.text}</p>
                      <p className="qi-card-meta">
                        <span>{marksText(question.marks)}</span>
                        <span>{DIFFICULTY_LABELS[question.difficulty]}</span>
                        <span>{TYPE_LABELS[question.questionType]}</span>
                        {question.topicName ? <span>{question.topicName}</span> : null}
                      </p>
                      {question.explanation ? (
                        <p className="qi-card-note">{question.explanation}</p>
                      ) : null}
                    </div>
                  </li>
                ))}
              </ul>

              <div className="qi-preview-actions">
                <button
                  type="button"
                  className="btn ghost sm"
                  onClick={() => {
                    setPreview(null);
                    setKeepPreview(new Set());
                  }}
                  disabled={savingPreview}
                >
                  Discard preview
                </button>
                <button
                  type="button"
                  className="btn primary sm"
                  onClick={() => void savePreview()}
                  disabled={savingPreview || keepPreview.size === 0}
                >
                  {savingPreview
                    ? 'Saving questions'
                    : `Save ${keepPreview.size} question(s) for review`}
                </button>
              </div>
            </div>
          ) : null}

          {subjects.length === 0 ? (
            <div className="panel panel-pad">
              <p className="empty-note">
                Add a subject with its syllabus before generating questions.
              </p>
            </div>
          ) : null}
        </section>
      ) : null}

      {tab === 'sets' ? (
        <section className="qi-section">
          <div className="panel panel-pad">
            <div className="qi-preview-head">
              <div>
                <p className="label">{editingSet ? 'Edit practice set' : 'New practice set'}</p>
                <h2 className="qi-panel-title">
                  {editingSet ? editingSet.title : 'Build a focused drill'}
                </h2>
              </div>
              {editingSet ? (
                <button
                  type="button"
                  className="text-btn"
                  onClick={() => {
                    setEditingSet(null);
                    setPickedIds([]);
                    setSetTitle('');
                    setSetError('');
                  }}
                >
                  Cancel edit
                </button>
              ) : null}
            </div>

            <div className="qi-generate-grid">
              <label className="field">
                <span className="label">Set name</span>
                <input
                  className="input"
                  value={setTitle}
                  onChange={(event) => setSetTitle(event.target.value)}
                  placeholder="Unit 1 drill"
                />
              </label>
              <label className="field">
                <span className="label">Unit</span>
                <select
                  className="input select"
                  value={setUnit}
                  onChange={(event) => {
                    setSetUnit(event.target.value);
                    setSetTopic('all');
                  }}
                >
                  <option value="all">Whole subject</option>
                  {unitOptions.map((unit) => (
                    <option key={unit.id} value={unit.id}>
                      {unit.label}
                    </option>
                  ))}
                </select>
              </label>
              <label className="field">
                <span className="label">Topic</span>
                <select
                  className="input select"
                  value={setTopic}
                  onChange={(event) => setSetTopic(event.target.value)}
                >
                  <option value="all">All topics</option>
                  {setFilterTopics.map((topic) => (
                    <option key={topic.id} value={topic.id}>
                      {topic.title}
                    </option>
                  ))}
                </select>
              </label>
              <label className="field">
                <span className="label">Marks</span>
                <select
                  className="input select"
                  value={setMarks}
                  onChange={(event) => setSetMarks(event.target.value)}
                >
                  <option value="all">All marks</option>
                  {MARK_CHOICES.map((marks) => (
                    <option key={marks} value={String(marks)}>
                      {marks} marks
                    </option>
                  ))}
                </select>
              </label>
              <label className="field">
                <span className="label">Difficulty</span>
                <select
                  className="input select"
                  value={setDifficulty}
                  onChange={(event) => setSetDifficulty(event.target.value)}
                >
                  <option value="all">All levels</option>
                  {Object.entries(DIFFICULTY_LABELS).map(([id, label]) => (
                    <option key={id} value={id}>
                      {label}
                    </option>
                  ))}
                </select>
              </label>
              <label className="field">
                <span className="label">How many</span>
                <input
                  className="input"
                  type="number"
                  min={1}
                  max={100}
                  value={setCount}
                  onChange={(event) => setSetCount(event.target.value)}
                />
              </label>
            </div>

            <label className="field">
              <span className="label">Search inside the bank</span>
              <input
                className="input"
                value={setQuery}
                onChange={(event) => setSetQuery(event.target.value)}
                placeholder="Scheduling, deadlock, normalization"
              />
            </label>

            <div className="qi-toggle-row">
              <label className="qi-toggle">
                <input
                  type="checkbox"
                  checked={includeManual}
                  onChange={(event) => setIncludeManual(event.target.checked)}
                />
                <span>Include manual questions</span>
              </label>
              <label className="qi-toggle">
                <input
                  type="checkbox"
                  checked={includeGenerated}
                  onChange={(event) => setIncludeGenerated(event.target.checked)}
                />
                <span>Include generated questions</span>
              </label>
              <label className="qi-toggle">
                <input
                  type="checkbox"
                  checked={includePyq}
                  onChange={(event) => setIncludePyq(event.target.checked)}
                />
                <span>Include previous year questions</span>
              </label>
            </div>

            <div className="qi-toolbar-line">
              <p className="muted-small">
                {pickedIds.length} question(s) chosen
                {pyqPick.length > 0 ? ` · ${pyqPick.length} PYQ(s) chosen` : ''}
              </p>
              <div className="qi-inline-actions">
                <button
                  type="button"
                  className="btn ghost sm"
                  onClick={() => void findCandidates()}
                  disabled={finding || !subjectId}
                >
                  {finding ? 'Finding questions' : 'Find matching questions'}
                </button>
                <button
                  type="button"
                  className="btn primary sm"
                  onClick={() => void saveSet()}
                  disabled={savingSet || !subjectId}
                >
                  {savingSet
                    ? 'Saving set'
                    : editingSet
                      ? 'Save set changes'
                      : 'Create practice set'}
                </button>
              </div>
            </div>

            {setError ? <p className="form-error">{setError}</p> : null}

            {candidates.length > 0 ? (
              <ul className="qi-candidate-list">
                {candidates.map((candidate) => (
                  <li key={candidate.id}>
                    <label className="qi-candidate">
                      <input
                        type="checkbox"
                        checked={pickedIds.includes(candidate.id ?? '')}
                        onChange={() => {
                          if (candidate.id) togglePicked(candidate.id);
                        }}
                      />
                      <span className="qi-candidate-body">
                        <span className="qi-badges">
                          <span className={`qi-badge source-${candidate.source}`}>
                            {SOURCE_LABELS[candidate.source]}
                          </span>
                          <span className="qi-badge marks">{marksText(candidate.marks)}</span>
                          {candidate.reviewStatus === 'pending' ? (
                            <span className="qi-badge review-pending">Awaiting review</span>
                          ) : null}
                        </span>
                        <span className="qi-candidate-text">{candidate.text}</span>
                      </span>
                    </label>
                  </li>
                ))}
              </ul>
            ) : null}

            {editingSet && editingSet.items.length > 0 ? (
              <div className="qi-edit-note">
                <p className="label">Questions already in this set</p>
                <ul className="qi-plain-list">
                  {editingSet.items.map((item: PracticeSetItem) => (
                    <li key={item.questionId}>
                      {marksText(item.marks)} · {item.text}
                    </li>
                  ))}
                </ul>
                <p className="fine-print">
                  Finding matching questions above replaces this selection when you
                  save.
                </p>
              </div>
            ) : null}

            {includePyqQuestions && evidence && evidence.items.length > 0 ? (
              <div className="qi-evidence">
                <p className="label">Previous year evidence</p>
                <p className="muted-small">
                  Add actual extracted questions to the set. Repeated questions are
                  historical evidence only, never a guarantee.
                </p>
                <ul className="qi-evidence-list">
                  {evidence.items.slice(0, 12).map((item) => (
                    <li key={item.questionId}>
                      <label className="qi-candidate">
                        <input
                          type="checkbox"
                          checked={pyqPick.includes(item.questionId)}
                          onChange={() => togglePyqPick(item.questionId)}
                        />
                        <span className="qi-candidate-body">
                          <span className="qi-evidence-meta">
                            {item.year} · Q{item.number} · {marksText(item.marks)}
                            {item.repeated
                              ? ` · appeared ${item.appearances} times`
                              : ''}
                            {item.topicName ? ` · ${item.topicName}` : ''}
                          </span>
                          <span className="qi-candidate-text">{item.text}</span>
                        </span>
                      </label>
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
          </div>

          <div className="qi-set-list">
            <div className="qi-preview-head">
              <p className="label">Saved practice sets</p>
              <span className="muted-small">
                {sets.length} {sets.length === 1 ? 'set' : 'sets'}
              </span>
            </div>

            {sets.length === 0 && !loading ? (
              <div className="panel panel-pad">
                <EmptyNote>
                  No practice sets yet. Build one above from the question bank or
                  from your extracted previous year questions.
                </EmptyNote>
              </div>
            ) : null}

            {sets.map((set) => {
              const resumable = sessions.filter(
                (session) =>
                  session.setId === set.id && session.status === 'in_progress'
              );
              return (
                <article className="panel qi-set-card" key={set.id}>
                  <div className="qi-set-head">
                    <div>
                      <h3 className="qi-set-title">{set.title}</h3>
                      <p className="qi-set-meta">
                        <span>{set.questionCount} question(s)</span>
                        <span>
                          {set.config.unitIds.length ? 'Unit drill' : 'Mixed subject'}
                        </span>
                        {set.config.marks.length > 0 ? (
                          <span>{set.config.marks.map(marksText).join(' · ')}</span>
                        ) : null}
                        <span>{set.config.includePyq ? 'PYQs allowed' : 'Bank only'}</span>
                      </p>
                    </div>
                    <span className="muted-small">Saved {formatStamp(set.updatedAt)}</span>
                  </div>

                  <div className="qi-set-actions">
                    <button
                      type="button"
                      className="btn primary sm"
                      onClick={() => void startSet(set)}
                      disabled={setBusy === set.id}
                    >
                      Start practice
                    </button>
                    {resumable.length > 0 ? (
                      <button
                        type="button"
                        className="btn ghost sm"
                        onClick={() => void openSession(resumable[0].id)}
                        disabled={resumingId === resumable[0].id}
                      >
                        {resumingId === resumable[0].id ? 'Opening' : 'Resume'}
                      </button>
                    ) : null}
                    <button
                      type="button"
                      className="btn ghost sm"
                      onClick={() => editSet(set)}
                    >
                      Edit set
                    </button>
                    <button
                      type="button"
                      className="btn ghost sm"
                      onClick={() => setConfirmSet(set.id)}
                    >
                      Delete
                    </button>
                  </div>

                  {confirmSet === set.id ? (
                    <div className="qi-confirm">
                      <p>
                        Delete “{set.title}”? Its practice sessions and results are
                        deleted too. The questions themselves stay in the question
                        bank.
                      </p>
                      <div className="qi-confirm-actions">
                        <button
                          type="button"
                          className="btn ghost sm"
                          onClick={() => setConfirmSet(null)}
                          disabled={setBusy === set.id}
                        >
                          Keep set
                        </button>
                        <button
                          type="button"
                          className="btn primary sm"
                          onClick={() => void deleteSet(set)}
                          disabled={setBusy === set.id}
                        >
                          {setBusy === set.id ? 'Deleting' : 'Delete set'}
                        </button>
                      </div>
                    </div>
                  ) : null}
                </article>
              );
            })}
          </div>
        </section>
      ) : null}

      {tab === 'practice' ? (
        <section className="qi-section">
          {!activeSession ? (
            <>
              <div className="panel panel-pad">
                <p className="label">Start practising</p>
                <h2 className="qi-panel-title">One question at a time</h2>
                <p className="muted-small qi-panel-note">
                  Open a saved set to start. Answers save as you go, and you can
                  resume an unfinished session later.
                </p>
                {inProgressSessions.length > 0 ? (
                  <ul className="qi-plain-list">
                    {inProgressSessions.map((session) => (
                      <li key={session.id}>
                        <span>{session.title}</span>
                        <span className="muted-small">
                          {session.answeredCount}/{session.questionCount} answered
                        </span>
                        <button
                          type="button"
                          className="btn ghost sm"
                          onClick={() => void openSession(session.id)}
                          disabled={resumingId === session.id}
                        >
                          {resumingId === session.id ? 'Opening' : 'Resume'}
                        </button>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="empty-note">
                    No unfinished session. Start one from a saved set.
                  </p>
                )}
              </div>
              <div className="panel panel-pad">
                <p className="label">Saved sets</p>
                {sets.length === 0 ? (
                  <EmptyNote>Build a practice set to begin.</EmptyNote>
                ) : (
                  <ul className="qi-plain-list">
                    {sets.map((set) => (
                      <li key={set.id}>
                        <span>{set.title}</span>
                        <span className="muted-small">{set.questionCount} questions</span>
                        <button
                          type="button"
                          className="btn ghost sm"
                          onClick={() => void startSet(set)}
                          disabled={setBusy === set.id}
                        >
                          Start
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </>
          ) : (
            <div className="qi-practice">
              <div className="panel panel-pad qi-practice-head">
                <div>
                  <p className="label">Practice session</p>
                  <h2 className="qi-panel-title">{activeSession.session.title}</h2>
                  <p className="muted-small">
                    {activeSession.session.questionCount} questions ·{' '}
                    {answeredCount} answered · {answeredCount === questionCount
                      ? 'every question has an answer'
                      : `${questionCount - answeredCount} still unanswered`}
                  </p>
                  <Bar
                    value={
                      questionCount > 0 ? Math.round((answeredCount / questionCount) * 100) : 0
                    }
                  />
                </div>
                <div className="qi-practice-head-actions">
                  {activeSession.session.status === 'in_progress' ? (
                    <button
                      type="button"
                      className="btn primary sm"
                      onClick={() => setConfirmSubmit(true)}
                    >
                      Submit practice
                    </button>
                  ) : (
                    <button
                      type="button"
                      className="btn ghost sm"
                      onClick={() => {
                        setActiveSession(null);
                        setTab('performance');
                        void loadResults(activeSession.session.id);
                      }}
                    >
                      Open results
                    </button>
                  )}
                </div>
              </div>

              {confirmSubmit ? (
                <div className="panel panel-pad qi-confirm">
                  <p>
                    Submit this practice session? Answers lock and the objective
                    marks are calculated. Written answers are not scored
                    automatically.
                  </p>
                  <div className="qi-confirm-actions">
                    <button
                      type="button"
                      className="btn ghost sm"
                      onClick={() => setConfirmSubmit(false)}
                      disabled={submitting}
                    >
                      Keep practising
                    </button>
                    <button
                      type="button"
                      className="btn primary sm"
                      onClick={() => void submitSession()}
                      disabled={submitting}
                    >
                      {submitting ? 'Submitting' : 'Submit practice'}
                    </button>
                  </div>
                </div>
              ) : null}

              <div className="qi-practice-nav" role="group" aria-label="Question navigation">
                {activeSession.questions.map((question, index) => {
                  const answer = activeSession.answers.find(
                    (entry) => entry.itemId === question.id
                  );
                  const answered = Boolean(
                    answer && (answer.answer.trim() || answer.selectedOption)
                  );
                  const className = [
                    'qi-nav-chip',
                    index === activeIndex ? 'on' : '',
                    answered ? 'answered' : 'blank',
                    answer?.markedForReview ? 'marked' : '',
                  ]
                    .filter(Boolean)
                    .join(' ');
                  return (
                    <button
                      type="button"
                      key={question.id}
                      className={className}
                      onClick={() => void moveTo(index)}
                      aria-current={index === activeIndex}
                    >
                      {index + 1}
                    </button>
                  );
                })}
              </div>

              {currentQuestion ? (
                <article className="panel qi-practice-card">
                  <div className="qi-practice-meta">
                    <span className="label">
                      Question {activeIndex + 1} of {questionCount}
                    </span>
                    <span className={`qi-badge marks`}>{marksText(currentQuestion.marks)}</span>
                    <span className={`qi-badge difficulty-${currentQuestion.difficulty}`}>
                      {DIFFICULTY_LABELS[currentQuestion.difficulty]}
                    </span>
                    <span className="muted-small">
                      {currentQuestion.source === 'pyq'
                        ? `Previous year question${currentQuestion.sourceYear ? ` · ${currentQuestion.sourceYear}` : ''}`
                        : SOURCE_LABELS[currentQuestion.source]}
                    </span>
                  </div>

                  <p className="qi-practice-text">{currentQuestion.text}</p>

                  <p className="qi-card-meta">
                    {currentQuestion.topicName ? (
                      <span>{currentQuestion.topicName}</span>
                    ) : null}
                    {currentQuestion.unitTitle ? (
                      <span>{currentQuestion.unitTitle}</span>
                    ) : null}
                    <span>{TYPE_LABELS[currentQuestion.questionType]}</span>
                  </p>

                  {currentOptions.length > 0 ? (
                    <div className="qi-options">
                      {currentOptions.map((option, index) => {
                        const letter = tabsFor(currentOptions)[index];
                        return (
                          <label
                            key={letter}
                            className={`qi-option ${
                              selectedOption === letter ? 'on' : ''
                            }`}
                          >
                            <input
                              type="radio"
                              name={`answer-${currentQuestion.id}`}
                              value={letter}
                              checked={selectedOption === letter}
                              disabled={activeSession.session.status !== 'in_progress'}
                              onChange={() => setSelectedOption(letter)}
                            />
                            <span className="qi-option-letter">{letter}</span>
                            <span>{option}</span>
                          </label>
                        );
                      })}
                      {selectedOption ? (
                        <button
                          type="button"
                          className="text-btn"
                          onClick={() => setSelectedOption('')}
                        >
                          Clear choice
                        </button>
                      ) : null}
                    </div>
                  ) : (
                    <label className="field">
                      <span className="label">Your answer</span>
                      <textarea
                        className="input qi-answer"
                        rows={7}
                        value={answerText}
                        onChange={(event) => setAnswerText(event.target.value)}
                        placeholder="Write the full answer you would give in the examination."
                        disabled={activeSession.session.status !== 'in_progress'}
                      />
                    </label>
                  )}

                  <label className="qi-toggle">
                    <input
                      type="checkbox"
                      checked={markedForReview}
                      onChange={(event) => setMarkedForReview(event.target.checked)}
                      disabled={activeSession.session.status !== 'in_progress'}
                    />
                    <span>Mark this question for review</span>
                  </label>

                  {saveNote ? <p className="muted-small">{saveNote}</p> : null}
                  {practiceError ? <p className="form-error">{practiceError}</p> : null}

                  <div className="qi-practice-actions">
                    <button
                      type="button"
                      className="btn ghost sm"
                      onClick={() => void moveTo(activeIndex - 1)}
                      disabled={activeIndex === 0 || savingAnswer}
                    >
                      Previous
                    </button>
                    <button
                      type="button"
                      className="btn ghost sm"
                      onClick={() => {
                        const nextUnanswered = activeSession.questions.findIndex(
                          (question, index) => {
                            if (index <= activeIndex) return false;
                            const answer = activeSession.answers.find(
                              (entry) => entry.itemId === question.id
                            );
                            return !answer || (!answer.answer.trim() && !answer.selectedOption);
                          }
                        );
                        const target =
                          nextUnanswered >= 0
                            ? nextUnanswered
                            : activeSession.questions.findIndex((question, index) => {
                                if (index <= activeIndex) return false;
                                const answer = activeSession.answers.find(
                                  (entry) => entry.itemId === question.id
                                );
                                return !answer || (!answer.answer.trim() && !answer.selectedOption);
                              });
                        const fallback = activeSession.questions.findIndex(
                          (question) => {
                            const answer = activeSession.answers.find(
                              (entry) => entry.itemId === question.id
                            );
                            return !answer || (!answer.answer.trim() && !answer.selectedOption);
                          }
                        );
                        const destination = target >= 0 ? target : fallback;
                        if (destination >= 0) void moveTo(destination);
                      }}
                      disabled={savingAnswer}
                    >
                      First unanswered
                    </button>
                    <button
                      type="button"
                      className="btn ghost sm"
                      onClick={() => void saveAnswer()}
                      disabled={savingAnswer || activeSession.session.status !== 'in_progress'}
                    >
                      {savingAnswer ? 'Saving' : 'Save answer'}
                    </button>
                    <button
                      type="button"
                      className="btn ghost sm"
                      onClick={() => void moveTo(activeIndex + 1)}
                      disabled={
                        activeIndex >= activeSession.questions.length - 1 || savingAnswer
                      }
                    >
                      Next
                    </button>
                  </div>

                  {storedAnswer?.updatedAt ? (
                    <p className="fine-print">Last saved {formatStamp(storedAnswer.updatedAt)}</p>
                  ) : null}
                </article>
              ) : null}
            </div>
          )}
        </section>
      ) : null}

      {tab === 'performance' ? (
        <section className="qi-section">
          {resultsError ? (
            <div className="panel panel-pad qi-notice">
              <p className="form-error">{resultsError}</p>
            </div>
          ) : null}

          {results ? (
            <>
              <div className="panel panel-pad">
                <div className="qi-preview-head">
                  <div>
                    <p className="label">Practice results</p>
                    <h2 className="qi-panel-title">Attempt summary</h2>
                  </div>
                  <span className="muted-small">Saved {formatStamp(results.createdAt)}</span>
                </div>

                <div className="qi-stats">
                  <div className="qi-stat">
                    <span className="qi-stat-value">{results.totalQuestions}</span>
                    <span className="qi-stat-label">Questions</span>
                    <span className="qi-stat-note">{results.attempted} attempted</span>
                  </div>
                  <div className="qi-stat">
                    <span className="qi-stat-value">{results.unanswered}</span>
                    <span className="qi-stat-label">Unanswered</span>
                    <span className="qi-stat-note">
                      {results.markedForReview} marked for review
                    </span>
                  </div>
                  <div className="qi-stat">
                    <span className="qi-stat-value">{results.mcqCorrect}</span>
                    <span className="qi-stat-label">MCQ correct</span>
                    <span className="qi-stat-note">
                      {results.mcqIncorrect} incorrect · {results.mcqTotal} MCQs
                    </span>
                  </div>
                  <div className="qi-stat">
                    <span className="qi-stat-value">{results.marksObtained}</span>
                    <span className="qi-stat-label">Marks obtained</span>
                    <span className="qi-stat-note">
                      of {results.marksAvailable} available ·{' '}
                      {results.scorableQuestions} scorable
                    </span>
                  </div>
                </div>

                <p className="qi-analysis-notice">{results.notice}</p>

                <div className="qi-dist-grid">
                  <PerformanceRows
                    title="Topic-wise performance"
                    rows={results.topicBreakdown}
                    note="Accuracy is shown only for questions with an objective answer key."
                  />
                  <PerformanceRows
                    title="Difficulty distribution"
                    rows={results.difficultyBreakdown}
                    note="Marks obtained count only objectively scored answers."
                  />
                </div>
              </div>

              <div className="panel panel-pad">
                <p className="label">Questions requiring revision</p>
                {results.revision.length === 0 ? (
                  <EmptyNote>
                    Nothing is flagged for revision. Unanswered questions, incorrect
                    multiple choice answers and marked questions appear here.
                  </EmptyNote>
                ) : (
                  <ul className="qi-revision-list">
                    {results.revision.map((item) => (
                      <li key={item.itemId}>
                        <div className="qi-revision-head">
                          <span>Question {item.number}</span>
                          <span className={`qi-badge marks`}>{marksText(item.marks)}</span>
                          <span className="qi-revision-reason">{item.reason}</span>
                        </div>
                        <p className="qi-revision-text">{item.text}</p>
                        {item.topicName ? (
                          <p className="muted-small">{item.topicName}</p>
                        ) : null}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </>
          ) : (
            <div className="panel panel-pad">
              <p className="label">Attempt history</p>
              <h2 className="qi-panel-title">Your practice attempts</h2>
              {sessions.length === 0 ? (
                <EmptyNote>
                  No practice attempts yet. Start a session from a saved practice
                  set, and its results will appear here.
                </EmptyNote>
              ) : (
                <ul className="qi-plain-list">
                  {sessions.map((session) => (
                    <li key={session.id}>
                      <span>{session.title}</span>
                      <span className="muted-small">
                        {session.status === 'submitted'
                          ? `Submitted ${session.submittedAt ? formatStamp(session.submittedAt) : ''}`
                          : `${session.answeredCount}/${session.questionCount} answered`}
                      </span>
                      {session.status === 'submitted' ? (
                        <button
                          type="button"
                          className="btn ghost sm"
                          onClick={() => void loadResults(session.id)}
                          disabled={resultsSessionId === session.id}
                        >
                          {resultsSessionId === session.id ? 'Opening' : 'Open results'}
                        </button>
                      ) : (
                        <button
                          type="button"
                          className="btn ghost sm"
                          onClick={() => void openSession(session.id)}
                          disabled={resumingId === session.id}
                        >
                          {resumingId === session.id ? 'Opening' : 'Resume'}
                        </button>
                      )}
                    </li>
                  ))}
                </ul>
              )}
              {submittedSessions.length > 0 && !results ? (
                <p className="fine-print">
                  Open a submitted attempt to see its saved topic-wise performance.
                </p>
              ) : null}
            </div>
          )}
        </section>
      ) : null}
    </div>
  );
}

function scopeLabelLabel(unitId: string, options: { id: string; label: string }[]) {
  return options.find((option) => option.id === unitId)?.label ?? 'the whole subject';
}
