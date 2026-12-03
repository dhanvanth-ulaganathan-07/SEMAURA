import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { Bar } from '../components/UI';
import { ApiError, MAX_PYQ_BYTES, MAX_PYQ_MB, PYQ_ACCEPT, api } from '../lib/api';
import { useStore } from '../lib/store';
import type {
  PyqAnalysis,
  PyqBucket,
  PyqGroup,
  PyqPaper,
  PyqQuestion,
  PyqReviewState,
} from '../lib/types';

type TabId = 'library' | 'analysis' | 'repeats' | 'explorer';

const TABS: { id: TabId; label: string }[] = [
  { id: 'library', label: 'Paper library' },
  { id: 'analysis', label: 'Analysis' },
  { id: 'repeats', label: 'Repeated questions' },
  { id: 'explorer', label: 'Question explorer' },
];

const STATUS_LABELS: Record<PyqPaper['status'], string> = {
  ready: 'Analysed',
  failed: 'Needs attention',
  processing: 'Processing',
};

const REVIEW_LABELS: Record<PyqReviewState, string> = {
  unreviewed: 'Awaiting review',
  confirmed: 'Confirmed repeat',
  dismissed: 'Not a duplicate',
};

const REASON_LABELS: Record<string, string> = {
  number_missing: 'Question number not read',
  marks_missing: 'Marks not identified',
  text_incomplete: 'Question text incomplete',
  unmapped: 'No syllabus topic matched',
};

function formatSize(bytes: number) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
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

function errorMessage(error: unknown, fallback: string) {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error) return error.message;
  return fallback;
}

function marksText(marks: number | null) {
  if (marks === null) return 'Marks not identified';
  return `${marks} ${marks === 1 ? 'mark' : 'marks'}`;
}

function percent(value: number) {
  return `${Math.round(value * 100)}%`;
}

function unitLabel(unitNumber: number | null, unitTitle: string) {
  if (unitNumber && unitTitle) return `Unit ${unitNumber} · ${unitTitle}`;
  if (unitNumber) return `Unit ${unitNumber}`;
  return unitTitle || 'Unmapped';
}

function Distribution({
  title,
  buckets,
  total,
  note,
}: {
  title: string;
  buckets: PyqBucket[];
  total: number;
  note?: string;
}) {
  return (
    <div className="pyq-dist">
      <p className="label">{title}</p>
      {buckets.length === 0 ? (
        <p className="muted-small">Nothing to show yet.</p>
      ) : (
        <ul className="pyq-dist-list">
          {buckets.map((bucket) => (
            <li key={bucket.label}>
              <span className="pyq-dist-label">{bucket.label}</span>
              <span className="pyq-bar-track" aria-hidden="true">
                <span
                  className="pyq-bar-fill"
                  style={{
                    width: `${
                      total > 0
                        ? Math.max(2, Math.round((bucket.count / total) * 100))
                        : 0
                    }%`,
                  }}
                />
              </span>
              <span className="pyq-dist-count">{bucket.count}</span>
            </li>
          ))}
        </ul>
      )}
      {note ? <p className="muted-small pyq-dist-note">{note}</p> : null}
    </div>
  );
}

export default function PYQIntelligence() {
  const { state } = useStore();
  const subjects = useMemo(
    () => state.subjects.filter((subject) => subject.source === 'syllabus'),
    [state.subjects]
  );

  const [subjectId, setSubjectId] = useState('');
  const [tab, setTab] = useState<TabId>('library');
  const [refreshKey, setRefreshKey] = useState(0);

  const [papers, setPapers] = useState<PyqPaper[]>([]);
  const [analysis, setAnalysis] = useState<PyqAnalysis | null>(null);
  const [groups, setGroups] = useState<PyqGroup[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState('');

  const [file, setFile] = useState<File | null>(null);
  const [dragging, setDragging] = useState(false);
  const [uploadYear, setUploadYear] = useState(String(new Date().getFullYear()));
  const [uploadTerm, setUploadTerm] = useState('');
  const [uploading, setUploading] = useState(false);
  const [progress, setProgress] = useState(0);
  const [uploadError, setUploadError] = useState('');
  const [uploadNotice, setUploadNotice] = useState('');
  const [notice, setNotice] = useState('');

  const [confirmId, setConfirmId] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [deleteError, setDeleteError] = useState('');

  const [queryText, setQueryText] = useState('');
  const [yearFilter, setYearFilter] = useState('all');
  const [marksFilter, setMarksFilter] = useState('all');
  const [unitFilter, setUnitFilter] = useState('all');
  const [reviewFilter, setReviewFilter] = useState<'all' | 'needs' | 'unmapped'>('all');
  const [questions, setQuestions] = useState<PyqQuestion[]>([]);
  const [questionsLoading, setQuestionsLoading] = useState(false);
  const [questionsError, setQuestionsError] = useState('');

  const [editingId, setEditingId] = useState<string | null>(null);
  const [editText, setEditText] = useState('');
  const [editMarks, setEditMarks] = useState('');
  const [editUnit, setEditUnit] = useState('');
  const [editTopic, setEditTopic] = useState('');
  const [editError, setEditError] = useState('');
  const [savingQuestion, setSavingQuestion] = useState(false);

  const [groupBusy, setGroupBusy] = useState('');
  const [groupError, setGroupError] = useState('');

  const subject = subjects.find((item) => item.id === subjectId);
  const units = subject?.units ?? [];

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
    setYearFilter('all');
    setMarksFilter('all');
    setUnitFilter('all');
    setReviewFilter('all');
    setEditingId(null);
    setQueryText('');
  }, [subjectId]);

  useEffect(() => {
    if (!subjectId) {
      setPapers([]);
      setAnalysis(null);
      setGroups([]);
      setLoading(false);
      return;
    }
    let alive = true;
    setLoading(true);
    Promise.all([
      api.listPyqPapers({ subjectId }),
      api.pyqAnalysis(subjectId),
      api.listPyqGroups(subjectId),
    ])
      .then(([paperList, analysisPayload, groupList]) => {
        if (!alive) return;
        setPapers(paperList);
        setAnalysis(analysisPayload);
        setGroups(groupList);
        setLoadError('');
      })
      .catch((error: unknown) => {
        if (!alive) return;
        setLoadError(errorMessage(error, 'The PYQ library could not be loaded.'));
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
    if (!subjectId) {
      setQuestions([]);
      return;
    }
    let alive = true;
    setQuestionsLoading(true);
    const timer = window.setTimeout(
      () => {
        api
          .listPyqQuestions({
            subjectId,
            query: queryText,
            year: yearFilter === 'all' ? undefined : Number(yearFilter),
            marks:
              marksFilter === 'all'
                ? undefined
                : marksFilter === 'missing'
                  ? 'missing'
                  : Number(marksFilter),
            unitId: unitFilter === 'all' ? undefined : unitFilter,
            review: reviewFilter === 'all' ? undefined : reviewFilter,
          })
          .then((list) => {
            if (!alive) return;
            setQuestions(list);
            setQuestionsError('');
          })
          .catch((error: unknown) => {
            if (!alive) return;
            setQuestionsError(errorMessage(error, 'The questions could not be loaded.'));
          })
          .finally(() => {
            if (!alive) return;
            setQuestionsLoading(false);
          });
      },
      queryText.trim() ? 320 : 0
    );
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
  }, [subjectId, queryText, yearFilter, marksFilter, unitFilter, reviewFilter, refreshKey]);

  const refresh = () => {
    setRefreshKey((value) => value + 1);
    const currentSubject = subjectId;
    if (currentSubject) {
      api
        .pyqAnalysis(currentSubject)
        .then((payload) => setAnalysis(payload))
        .catch(() => undefined);
      api
        .listPyqGroups(currentSubject)
        .then((list) => setGroups(list))
        .catch(() => undefined);
    }
  };

  const chooseFile = (picked?: File | null) => {
    if (!picked) return;
    if (!picked.name.toLowerCase().endsWith('.pdf')) {
      setUploadError('Question papers are added as PDF. Export this paper as a PDF and choose it again.');
      return;
    }
    if (picked.size === 0) {
      setUploadError('That file is empty. Choose the paper you want to analyse.');
      return;
    }
    if (picked.size > MAX_PYQ_BYTES) {
      setUploadError(
        `That file is ${formatSize(picked.size)}. The limit is ${MAX_PYQ_MB} MB — upload a smaller export.`
      );
      return;
    }
    setFile(picked);
    setUploadError('');
    setUploadNotice('');
  };

  const upload = async () => {
    if (uploading) return;
    if (!subjectId) {
      setUploadError('Add a subject from its syllabus first — papers attach to a subject.');
      return;
    }
    if (!file) {
      setUploadError('Choose the question paper PDF to analyse.');
      return;
    }
    const year = Number(uploadYear);
    if (!Number.isInteger(year) || year < 1950 || year > 2100) {
      setUploadError('Enter the examination year as a four-digit year, such as 2024.');
      return;
    }
    setUploading(true);
    setProgress(0);
    setUploadError('');
    setUploadNotice('');
    setNotice('');
    try {
      const paper = await api.uploadPyqPaper(
        { file, subjectId, examYear: year, examTerm: uploadTerm },
        { onProgress: (value) => setProgress(value) }
      );
      setFile(null);
      setUploadTerm('');
      setProgress(100);
      refresh();
      setTab('library');
      if (paper.status === 'failed') {
        setUploadError(
          paper.error?.message ?? 'The paper was stored, but its questions could not be read.'
        );
      } else {
        setUploadNotice(
          `${paper.name} was analysed. ${paper.message} Review the extracted questions in the Question explorer.`
        );
      }
    } catch (error) {
      setUploadError(errorMessage(error, 'The paper could not be uploaded.'));
    } finally {
      setUploading(false);
    }
  };

  const removePaper = async (paper: PyqPaper) => {
    setDeletingId(paper.id);
    setDeleteError('');
    try {
      await api.deletePyqPaper(paper.id);
      setPapers((current) => current.filter((item) => item.id !== paper.id));
      setConfirmId(null);
      setUploadNotice('');
      setNotice(`${paper.name} and its extracted questions were deleted.`);
      refresh();
    } catch (error) {
      setDeleteError(errorMessage(error, 'The paper could not be deleted.'));
    } finally {
      setDeletingId(null);
    }
  };

  const reviewGroup = async (group: PyqGroup, reviewState: PyqReviewState) => {
    setGroupBusy(group.id);
    setGroupError('');
    try {
      const updated = await api.reviewPyqGroup(group.id, reviewState);
      setGroups((current) =>
        current.map((item) => (item.id === updated.id ? updated : item))
      );
      if (subjectId) {
        api
          .pyqAnalysis(subjectId)
          .then((payload) => setAnalysis(payload))
          .catch(() => undefined);
      }
    } catch (error) {
      setGroupError(errorMessage(error, 'The group review could not be saved.'));
    } finally {
      setGroupBusy('');
    }
  };

  const startEdit = (question: PyqQuestion) => {
    setEditingId(question.id);
    setEditText(question.text);
    setEditMarks(question.marks === null ? '' : String(question.marks));
    setEditUnit(question.unitId ?? '');
    setEditTopic(question.topicId ?? '');
    setEditError('');
    setNotice('');
  };

  const clearEditError = () => {
    if (editError) setEditError('');
  };

  const editUnitTopics = useMemo(
    () => units.find((unit) => unit.id === editUnit)?.topics ?? [],
    [units, editUnit]
  );

  const saveEdit = async (question: PyqQuestion) => {
    const text = editText.trim();
    if (!text) {
      setEditError('The question text cannot be empty.');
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

    const patch: {
      text?: string;
      marks?: number | null;
      unitId?: string | null;
      topicId?: string | null;
    } = {};
    if (text !== question.text) patch.text = text;
    if (marks !== question.marks) patch.marks = marks;
    if ((question.unitId ?? '') !== editUnit) patch.unitId = editUnit || null;
    if ((question.topicId ?? '') !== editTopic) patch.topicId = editTopic || null;

    if (!Object.keys(patch).length) {
      setEditingId(null);
      return;
    }

    setSavingQuestion(true);
    setEditError('');
    try {
      const updated = await api.updatePyqQuestion(question.id, patch);
      setQuestions((current) =>
        current.map((item) => (item.id === updated.id ? updated : item))
      );
      setEditingId(null);
      setNotice('Question updated. Repeat groups and analysis were recalculated.');
      if (subjectId) {
        api
          .listPyqGroups(subjectId)
          .then((list) => setGroups(list))
          .catch(() => undefined);
        api
          .pyqAnalysis(subjectId)
          .then((payload) => setAnalysis(payload))
          .catch(() => undefined);
      }
    } catch (error) {
      setEditError(errorMessage(error, 'The question could not be updated.'));
    } finally {
      setSavingQuestion(false);
    }
  };

  const years = analysis?.years ?? [];
  const markOptions = (analysis?.markBuckets ?? []).filter(
    (bucket) => bucket.value !== null && bucket.value !== undefined
  );
  const filtersActive =
    queryText.trim().length > 0 ||
    yearFilter !== 'all' ||
    marksFilter !== 'all' ||
    unitFilter !== 'all' ||
    reviewFilter !== 'all';

  const reviewCount = analysis?.reviewCount ?? 0;

  return (
    <div className="page">
      <header className="page-head">
        <p className="eyebrow">Previous year papers</p>
        <div className="head-row">
          <div>
            <h1 className="display">PYQ Intelligence</h1>
            <p className="page-sub">
              Read your own previous year papers and see what they actually contain: the
              questions asked, the marks, the repeats and the syllabus units they touched.
              Nothing here is generated or predicted.
            </p>
          </div>
          <Link className="btn ghost" to="/subjects">
            Open subjects
          </Link>
        </div>
      </header>

      <section className="panel panel-pad pyq-scope">
        {subjects.length === 0 ? (
          <p className="empty-note">
            Question papers attach to a subject created from its syllabus.{' '}
            <Link className="text-link" to="/subjects/new">
              Add a subject
            </Link>{' '}
            first, then upload its previous year papers here.
          </p>
        ) : (
          <>
            <label className="field pyq-scope-field">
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
            <div className="pyq-scope-meta">
              <span>
                {loadError
                  ? 'Papers not loaded'
                  : analysis
                    ? `${analysis.papersUsed} of ${analysis.paperCount} paper(s) used`
                    : 'No papers yet'}
              </span>
              <span>
                {loadError
                  ? 'Counts unavailable'
                  : analysis
                    ? `${analysis.questionCount} questions`
                    : '0 questions'}
              </span>
              {!loadError && reviewCount > 0 ? <span>{reviewCount} to review</span> : null}
            </div>
          </>
        )}
      </section>

      {loadError ? (
        <div className="panel panel-pad pyq-notice">
          <p className="form-error">{loadError}</p>
          <button type="button" className="btn ghost sm" onClick={refresh}>
            Try again
          </button>
        </div>
      ) : null}

      <div className="pyq-layout">
        <aside className="panel panel-pad pyq-upload">
          <p className="label">Add a question paper</p>
          <h2 className="pyq-upload-title">One PDF per examination</h2>

          {subjects.length === 0 ? (
            <p className="empty-note">Add a subject before uploading a paper.</p>
          ) : (
            <>
              <label className="field">
                <span className="label">Examination year</span>
                <input
                  className="input"
                  type="number"
                  min={1950}
                  max={2100}
                  value={uploadYear}
                  onChange={(event) => setUploadYear(event.target.value)}
                  disabled={uploading}
                />
              </label>

              <label className="field">
                <span className="label">Examination detail (optional)</span>
                <input
                  className="input"
                  value={uploadTerm}
                  onChange={(event) => setUploadTerm(event.target.value)}
                  placeholder="End semester, Semester V, supplementary"
                  disabled={uploading}
                />
              </label>

              <label
                className={`drop ${dragging ? 'dragging' : ''} ${file ? 'filled' : ''}`}
                onDragOver={(event) => {
                  event.preventDefault();
                  setDragging(true);
                }}
                onDragLeave={() => setDragging(false)}
                onDrop={(event) => {
                  event.preventDefault();
                  setDragging(false);
                  chooseFile(event.dataTransfer.files?.[0]);
                }}
              >
                <input
                  type="file"
                  accept={PYQ_ACCEPT}
                  disabled={uploading}
                  onChange={(event) => {
                    chooseFile(event.target.files?.[0]);
                    event.target.value = '';
                  }}
                />
                <span className="drop-title">
                  {file ? 'Paper attached' : 'Drop the paper here'}
                </span>
                <span className="drop-copy">
                  {file
                    ? `${file.name} · ${formatSize(file.size)}`
                    : `PDF with selectable text · up to ${MAX_PYQ_MB} MB`}
                </span>
                <span className="drop-action">
                  {file ? 'Replace paper' : 'Choose PDF'}
                </span>
              </label>

              {file ? (
                <button
                  type="button"
                  className="text-btn pyq-remove-file"
                  onClick={() => setFile(null)}
                  disabled={uploading}
                >
                  Remove paper
                </button>
              ) : null}

              {uploading ? (
                <div className="pyq-progress">
                  <Bar value={progress} />
                  <p className="process-note">
                    {progress < 100
                      ? `${progress}% uploaded`
                      : 'Reading pages and questions.'}
                  </p>
                </div>
              ) : null}

              {uploadError ? <p className="form-error">{uploadError}</p> : null}
              {uploadNotice ? <p className="save-notice">{uploadNotice}</p> : null}

              <button
                type="button"
                className="btn primary pyq-upload-btn"
                onClick={() => void upload()}
                disabled={uploading || !file}
              >
                {uploading ? 'Analysing paper' : 'Add and analyse paper'}
              </button>

              <p className="fine-print">
                Pages are read on this machine with PyMuPDF. Questions, marks and syllabus
                matches come from your paper and your uploaded syllabus only.
              </p>
            </>
          )}
        </aside>

        <section className="pyq-main">
          <div className="pyq-tabs" role="tablist" aria-label="PYQ sections">
            {TABS.map((item) => (
              <button
                key={item.id}
                type="button"
                role="tab"
                aria-selected={tab === item.id}
                className={`pyq-tab ${tab === item.id ? 'on' : ''}`}
                onClick={() => setTab(item.id)}
              >
                {item.label}
              </button>
            ))}
          </div>

          {notice ? <p className="save-notice pyq-notice-inline">{notice}</p> : null}

          {loading ? (
            <p className="empty-note pyq-loading">Loading your papers.</p>
          ) : null}

          {tab === 'library' ? (
            <div className="pyq-section">
              {papers.length === 0 && !loading && !loadError ? (
                <div className="panel panel-pad pyq-empty">
                  <p className="empty-note">
                    No papers for this subject yet. Upload a previous year paper and its
                    questions will appear here.
                  </p>
                </div>
              ) : null}

              {papers.map((paper) => (
                <article className="panel pyq-paper" key={paper.id}>
                  <div className="pyq-paper-head">
                    <h3 className="pyq-paper-title">{paper.name}</h3>
                    <span className={`pyq-status ${paper.status}`}>
                      {STATUS_LABELS[paper.status]}
                    </span>
                  </div>
                  <p className="pyq-paper-meta">
                    <span>{paper.subjectName}</span>
                    <span>{paper.examYear}</span>
                    {paper.examTerm ? <span>{paper.examTerm}</span> : null}
                    <span>
                      {paper.pageCount
                        ? `${paper.pageCount} ${paper.pageCount === 1 ? 'page' : 'pages'}`
                        : 'Pages not read'}
                    </span>
                    <span>
                      {paper.questionCount}{' '}
                      {paper.questionCount === 1 ? 'question' : 'questions'}
                    </span>
                    <span>{formatSize(paper.size)}</span>
                    <span>Added {formatStamp(paper.createdAt)}</span>
                  </p>
                  {paper.status === 'failed' ? (
                    <p className="pyq-paper-error">
                      {paper.error?.message ?? paper.message}
                    </p>
                  ) : null}
                  {paper.warnings.length > 0 ? (
                    <p className="muted-small pyq-paper-warning">{paper.warnings[0]}</p>
                  ) : null}

                  <div className="pyq-paper-actions">
                    <a
                      className="btn ghost sm"
                      href={api.pyqFileUrl(paper.id)}
                      target="_blank"
                      rel="noreferrer"
                    >
                      Open paper
                    </a>
                    <a className="btn ghost sm" href={api.pyqFileUrl(paper.id, true)}>
                      Download
                    </a>
                    <button
                      type="button"
                      className="btn ghost sm"
                      onClick={() => {
                        setTab('explorer');
                        setQueryText('');
                        setYearFilter(String(paper.examYear));
                        setReviewFilter('all');
                        setUnitFilter('all');
                        setMarksFilter('all');
                      }}
                    >
                      View questions
                    </button>
                    <button
                      type="button"
                      className="btn ghost sm pyq-delete"
                      onClick={() => {
                        setConfirmId(paper.id);
                        setDeleteError('');
                      }}
                    >
                      Delete
                    </button>
                  </div>

                  {confirmId === paper.id ? (
                    <div className="pyq-confirm">
                      <p>
                        Delete “{paper.name}”? Its stored PDF, its extracted questions and its
                        repeat groups for this subject are removed.
                      </p>
                      {deleteError ? <p className="form-error">{deleteError}</p> : null}
                      <div className="pyq-confirm-actions">
                        <button
                          type="button"
                          className="btn ghost sm"
                          onClick={() => setConfirmId(null)}
                          disabled={deletingId === paper.id}
                        >
                          Keep paper
                        </button>
                        <button
                          type="button"
                          className="btn primary sm"
                          onClick={() => void removePaper(paper)}
                          disabled={deletingId === paper.id}
                        >
                          {deletingId === paper.id ? 'Deleting' : 'Delete paper'}
                        </button>
                      </div>
                    </div>
                  ) : null}
                </article>
              ))}
            </div>
          ) : null}

          {tab === 'analysis' ? (
            <div className="pyq-section">
              {!analysis ? (
                loadError ? null : (
                  <p className="empty-note">
                    Choose a subject with uploaded papers to see its analysis.
                  </p>
                )
              ) : (
                <>
                  <div className="panel panel-pad pyq-analysis">
                    <p className="label">Subject analysis</p>
                    <h2 className="pyq-panel-title">{analysis.subjectName}</h2>
                    <p className={`pyq-analysis-notice ${analysis.isEmpty ? 'insufficient' : ''}`}>
                      {analysis.notice}
                    </p>
                    <div className="pyq-stats">
                      <div className="pyq-stat">
                        <span className="pyq-stat-value">{analysis.papersUsed}</span>
                        <span className="pyq-stat-label">Papers analysed</span>
                        <span className="pyq-stat-note">
                          {analysis.paperCount} uploaded in total
                        </span>
                      </div>
                      <div className="pyq-stat">
                        <span className="pyq-stat-value">{analysis.questionCount}</span>
                        <span className="pyq-stat-label">Questions extracted</span>
                        <span className="pyq-stat-note">Across every year</span>
                      </div>
                      <div className="pyq-stat">
                        <span className="pyq-stat-value">{analysis.repeatedGroupCount}</span>
                        <span className="pyq-stat-label">Repeated groups</span>
                        <span className="pyq-stat-note">
                          {analysis.exactGroupCount} exact · {analysis.similarGroupCount} similar
                        </span>
                      </div>
                      <div className="pyq-stat">
                        <span className="pyq-stat-value">{analysis.unmappedCount}</span>
                        <span className="pyq-stat-label">Unmapped questions</span>
                        <span className="pyq-stat-note">{analysis.reviewCount} need review</span>
                      </div>
                    </div>
                  </div>

                  <div className="panel panel-pad pyq-dist-panel">
                    <div className="pyq-dist-grid">
                      <Distribution
                        title="Marks distribution"
                        buckets={analysis.markBuckets}
                        total={analysis.questionCount}
                        note="Counted from the marks printed on each question."
                      />
                      <Distribution
                        title="Year-wise distribution"
                        buckets={analysis.yearBuckets}
                        total={analysis.questionCount}
                        note="Each uploaded paper contributes its own year."
                      />
                      <Distribution
                        title="Unit-wise distribution"
                        buckets={analysis.unitBuckets}
                        total={analysis.questionCount}
                        note="Unmapped means no syllabus unit matched with enough evidence."
                      />
                      <Distribution
                        title="Topic frequency"
                        buckets={analysis.topicBuckets}
                        total={analysis.questionCount}
                        note="Only topics from your uploaded syllabus are used."
                      />
                    </div>
                  </div>

                  <div className="pyq-disclaimer">
                    Historical frequency only. A repeated question is not a prediction and is
                    never guaranteed to appear in a future examination.
                  </div>
                </>
              )}
            </div>
          ) : null}

          {tab === 'repeats' ? (
            <div className="pyq-section">
              <div className="panel panel-pad pyq-section-head">
                <div>
                  <p className="label">Repeated questions</p>
                  <p className="muted-small">
                    Exact repeats use identical wording. Similar questions passed the token and
                    similarity thresholds and can be corrected by you.
                  </p>
                </div>
                <span className="muted-small">
                  {groups.length} {groups.length === 1 ? 'group' : 'groups'}
                </span>
              </div>

              {groupError ? <p className="form-error">{groupError}</p> : null}

              {groups.length === 0 && !loadError ? (
                <div className="panel panel-pad pyq-empty">
                  <p className="empty-note">
                    No repeats found. Upload papers from more years, or newer questions, to
                    compare them.
                  </p>
                </div>
              ) : null}

              {groups.map((group) => (
                <article className="panel pyq-group" key={group.id}>
                  <div className="pyq-group-head">
                    <div>
                      <div className="pyq-group-badges">
                        <span className={`pyq-badge ${group.kind}`}>
                          {group.kind === 'exact' ? 'Exact repeat' : 'Similar wording'}
                        </span>
                        <span className={`pyq-badge review-${group.reviewState}`}>
                          {REVIEW_LABELS[group.reviewState]}
                        </span>
                      </div>
                      <h3 className="pyq-group-label">{group.label}</h3>
                    </div>
                    <div className="pyq-group-score">
                      <span className="pyq-stat-value">{group.appearances}</span>
                      <span className="pyq-stat-label">appearances</span>
                    </div>
                  </div>

                  <p className="pyq-group-meta">
                    <span>{group.years.join(', ')}</span>
                    <span>{marksText(group.marks)}</span>
                    <span>
                      {group.unitTitle || 'Unmapped'}
                      {group.topicName ? ` · ${group.topicName}` : ''}
                    </span>
                    <span>Similarity {percent(group.confidence)}</span>
                    <span>{group.method}</span>
                  </p>

                  <ul className="pyq-group-items">
                    {group.items.map((item) => (
                      <li key={item.questionId}>
                        <div className="pyq-group-item-head">
                          <span className="pyq-group-item-ref">
                            {item.examYear} · Q{item.number}
                            {item.section ? ` · ${item.section}` : ''}
                            {item.page ? ` · page ${item.page}` : ''}
                          </span>
                          <span className="pyq-group-item-marks">{marksText(item.marks)}</span>
                        </div>
                        <p className="pyq-group-item-text">{item.text}</p>
                      </li>
                    ))}
                  </ul>

                  <div className="pyq-group-actions">
                    <button
                      type="button"
                      className="btn ghost sm"
                      onClick={() => void reviewGroup(group, 'confirmed')}
                      disabled={groupBusy === group.id || group.reviewState === 'confirmed'}
                    >
                      Confirm repeat
                    </button>
                    <button
                      type="button"
                      className="btn ghost sm"
                      onClick={() => void reviewGroup(group, 'dismissed')}
                      disabled={groupBusy === group.id || group.reviewState === 'dismissed'}
                    >
                      Not a duplicate
                    </button>
                    {group.reviewState !== 'unreviewed' ? (
                      <button
                        type="button"
                        className="btn ghost sm"
                        onClick={() => void reviewGroup(group, 'unreviewed')}
                        disabled={groupBusy === group.id}
                      >
                        Reset review
                      </button>
                    ) : null}
                  </div>
                  {group.reviewState === 'dismissed' ? (
                    <p className="muted-small pyq-group-note">
                      Dismissed groups stay visible here but are excluded from the analysis
                      counts.
                    </p>
                  ) : null}
                </article>
              ))}
            </div>
          ) : null}

          {tab === 'explorer' ? (
            <div className="pyq-section">
              <div className="panel panel-pad pyq-toolbar">
                <div className="pyq-filters">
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
                    <span className="label">Year</span>
                    <select
                      className="input select"
                      value={yearFilter}
                      onChange={(event) => setYearFilter(event.target.value)}
                    >
                      <option value="all">All years</option>
                      {years.map((year) => (
                        <option key={year} value={String(year)}>
                          {year}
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
                      {markOptions.map((bucket) => (
                        <option key={bucket.label} value={String(bucket.value)}>
                          {bucket.label}
                        </option>
                      ))}
                      <option value="missing">Marks not identified</option>
                    </select>
                  </label>
                  <label className="field">
                    <span className="label">Unit</span>
                    <select
                      className="input select"
                      value={unitFilter}
                      onChange={(event) => setUnitFilter(event.target.value)}
                    >
                      <option value="all">All units</option>
                      {units.map((unit) => (
                        <option key={unit.id} value={unit.id}>
                          {unit.number ? `Unit ${unit.number} · ${unit.title}` : unit.title}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="field">
                    <span className="label">Review</span>
                    <select
                      className="input select"
                      value={reviewFilter}
                      onChange={(event) =>
                        setReviewFilter(event.target.value as 'all' | 'needs' | 'unmapped')
                      }
                    >
                      <option value="all">Everything</option>
                      <option value="needs">Needs review</option>
                      <option value="unmapped">Unmapped only</option>
                    </select>
                  </label>
                </div>
                <div className="pyq-toolbar-line">
                  <p className="muted-small">
                    {questions.length}{' '}
                    {questions.length === 1 ? 'question' : 'questions'}
                    {questionsLoading ? ' · updating' : ''}
                  </p>
                  {filtersActive ? (
                    <button
                      type="button"
                      className="text-btn"
                      onClick={() => {
                        setQueryText('');
                        setYearFilter('all');
                        setMarksFilter('all');
                        setUnitFilter('all');
                        setReviewFilter('all');
                      }}
                    >
                      Clear filters
                    </button>
                  ) : null}
                </div>
              </div>

              {questionsError ? (
                <div className="panel panel-pad pyq-notice">
                  <p className="form-error">{questionsError}</p>
                </div>
              ) : null}

              {!questionsLoading && !questionsError && !loadError && questions.length === 0 ? (
                <div className="panel panel-pad pyq-empty">
                  <p className="empty-note">
                    {filtersActive
                      ? 'No questions match these filters. Clear them to see every extracted question.'
                      : 'No questions extracted yet. Upload a paper with numbered questions.'}
                  </p>
                </div>
              ) : null}

              {questions.map((question) => (
                <article className="panel pyq-question" key={question.id}>
                  <div className="pyq-question-head">
                    <span className="pyq-question-ref">
                      Q{question.number} · {question.examYear}
                      {question.section ? ` · ${question.section}` : ''}
                      {question.page ? ` · page ${question.page}` : ''}
                    </span>
                    <span className="pyq-badge marks">{marksText(question.marks)}</span>
                    {question.needsReview ? (
                      <span className="pyq-badge review-needs">
                        {REASON_LABELS[question.reviewReason] ?? 'Needs review'}
                      </span>
                    ) : null}
                  </div>

                  <p className="pyq-question-text">{question.text}</p>

                  <p className="pyq-question-meta">
                    <span>{question.paperName}</span>
                    <span>{unitLabel(question.unitNumber, question.unitTitle)}</span>
                    {question.topicName ? <span>{question.topicName}</span> : null}
                    {question.topicId ? (
                      <span>Mapping confidence {percent(question.mappingConfidence)}</span>
                    ) : (
                      <span>No topic match</span>
                    )}
                  </p>

                  <div className="pyq-question-actions">
                    <button
                      type="button"
                      className="btn ghost sm"
                      onClick={() => startEdit(question)}
                    >
                      Edit question
                    </button>
                    <a
                      className="btn ghost sm"
                      href={`${api.pyqFileUrl(question.paperId)}${
                        question.page ? `#page=${question.page}` : ''
                      }`}
                      target="_blank"
                      rel="noreferrer"
                    >
                      Open source
                    </a>
                  </div>

                  {editingId === question.id ? (
                    <form
                      className="pyq-edit"
                      noValidate
                      onSubmit={(event) => {
                        event.preventDefault();
                        void saveEdit(question);
                      }}
                    >
                      <label className="field pyq-edit-text">
                        <span className="label">Question text</span>
                        <textarea
                          className="input"
                          rows={3}
                          value={editText}
                          onChange={(event) => {
                            setEditText(event.target.value);
                            clearEditError();
                          }}
                          autoFocus
                        />
                      </label>
                      <div className="pyq-edit-grid">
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
                              clearEditError();
                            }}
                            placeholder="Not identified"
                          />
                        </label>
                        <label className="field">
                          <span className="label">Unit</span>
                          <select
                            className="input select"
                            value={editUnit}
                            onChange={(event) => {
                              const nextUnit = event.target.value;
                              setEditUnit(nextUnit);
                              clearEditError();
                              const stillValid = units
                                .find((unit) => unit.id === nextUnit)
                                ?.topics.some((topic) => topic.id === editTopic);
                              if (!stillValid) setEditTopic('');
                            }}
                          >
                            <option value="">No unit</option>
                            {units.map((unit) => (
                              <option key={unit.id} value={unit.id}>
                                {unit.number ? `Unit ${unit.number} · ${unit.title}` : unit.title}
                              </option>
                            ))}
                          </select>
                        </label>
                        <label className="field">
                          <span className="label">Topic</span>
                          <select
                            className="input select"
                            value={editTopic}
                            onChange={(event) => {
                              setEditTopic(event.target.value);
                              clearEditError();
                            }}
                            disabled={!editUnit}
                          >
                            <option value="">
                              {editUnit ? 'No topic' : 'Choose a unit first'}
                            </option>
                            {editUnitTopics.map((topic) => (
                              <option key={topic.id} value={topic.id}>
                                {topic.title}
                              </option>
                            ))}
                          </select>
                        </label>
                      </div>
                      {editError ? <p className="form-error">{editError}</p> : null}
                      <div className="pyq-edit-actions">
                        <button
                          type="button"
                          className="btn ghost sm"
                          onClick={() => setEditingId(null)}
                          disabled={savingQuestion}
                        >
                          Cancel
                        </button>
                        <button
                          type="submit"
                          className="btn primary sm"
                          disabled={savingQuestion}
                        >
                          {savingQuestion ? 'Saving' : 'Save correction'}
                        </button>
                      </div>
                    </form>
                  ) : null}
                </article>
              ))}
            </div>
          ) : null}
        </section>
      </div>
    </div>
  );
}
