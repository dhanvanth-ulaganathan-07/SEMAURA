import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ApiError, api, payloadToSubject } from '../lib/api';
import { useStore } from '../lib/store';
import { isoLocal } from '../lib/utils';

type Phase = 'form' | 'processing' | 'error';

const SEMESTERS = ['Semester 1', 'Semester 2', 'Semester 3', 'Semester 4', 'Semester 5', 'Semester 6', 'Semester 7', 'Semester 8'];
const MAX_BYTES = 25 * 1024 * 1024;

const STAGES = [
  { number: 1, label: 'Uploading syllabus', hint: 'The PDF is sent to your analysis service.' },
  { number: 2, label: 'Extracting document text', hint: 'Every page is read in order; scans use OCR when enabled.' },
  { number: 3, label: 'Identifying units and topics', hint: 'Unit headings and the topics beneath them are located.' },
  { number: 4, label: 'Organizing syllabus', hint: 'Numbering is checked and the structure is saved.' },
  { number: 5, label: 'Final verification', hint: 'Anything uncertain is flagged for you to review.' },
];

function formatSize(bytes: number) {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function errorMessage(error: unknown) {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error) return error.message;
  return 'Something went wrong while processing this syllabus.';
}

export default function AddSubject() {
  const { state, upsertSubject } = useStore();
  const navigate = useNavigate();

  const [phase, setPhase] = useState<Phase>('form');
  const [name, setName] = useState('');
  const [code, setCode] = useState('');
  const [semester, setSemester] = useState(
    SEMESTERS.includes(state.profile.semester) ? state.profile.semester : 'Semester 5'
  );
  const [examDate, setExamDate] = useState('');
  const [syllabus, setSyllabus] = useState<File | null>(null);
  const [notes, setNotes] = useState<File | null>(null);
  const [papers, setPapers] = useState<File | null>(null);
  const [dragging, setDragging] = useState(false);
  const [error, setError] = useState('');
  const [stage, setStage] = useState(1);
  const [progress, setProgress] = useState(0);
  const [stageMessage, setStageMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const [subjectId, setSubjectId] = useState<string | null>(null);
  const alive = useRef(true);

  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  const chooseSyllabus = (file?: File | null) => {
    if (!file) return;
    if (!file.name.toLowerCase().endsWith('.pdf')) {
      setError('Only PDF files are accepted. Export your syllabus as a PDF and upload it again.');
      return;
    }
    if (file.size === 0) {
      setError('That file is empty. Export the full syllabus and upload it again.');
      return;
    }
    if (file.size > MAX_BYTES) {
      setError(`That file is ${formatSize(file.size)}. The limit is 25 MB — upload the syllabus section on its own.`);
      return;
    }
    setSyllabus(file);
    setError('');
  };

  const follow = async (nextSubjectId: string, documentId: string) => {
    const deadline = Date.now() + 5 * 60 * 1000;
    for (;;) {
      if (!alive.current) return;
      const status = await api.getStatus(documentId);
      if (!alive.current) return;

      setStage(Math.min(5, Math.max(2, status.stage)));
      setStageMessage(status.message || status.stageLabel);

      if (status.status === 'failed') {
        throw new ApiError(
          status.error?.code ?? 'processing_failed',
          status.error?.message ?? 'The syllabus could not be processed.',
          422,
          status.retryable
        );
      }

      if (status.status === 'ready') {
        const full = await api.getSyllabus(nextSubjectId);
        if (!alive.current) return;
        upsertSubject(payloadToSubject(full));
        navigate(`/subjects/${nextSubjectId}`);
        return;
      }

      if (Date.now() > deadline) {
        throw new ApiError(
          'processing_timeout',
          'The analysis is taking longer than expected. Retry, or check the backend log for errors.',
          504,
          true
        );
      }
      await new Promise((resolve) => window.setTimeout(resolve, 1200));
    }
  };

  const start = async () => {
    if (busy) return;
    if (!syllabus) {
      setError('Upload your syllabus PDF — it is the only file SEMAURA needs.');
      return;
    }
    setError('');
    setPhase('processing');
    setBusy(true);
    setStage(1);
    setProgress(0);
    setStageMessage('Sending the PDF to the analysis service.');

    try {
      const handlers = {
        onProgress: (percent: number) => {
          if (!alive.current) return;
          setProgress(percent);
          if (percent >= 100) {
            setStage(2);
            setStageMessage('Upload complete. Opening the document.');
          }
        },
      };

      const payload = subjectId
        ? await api.uploadSyllabus(subjectId, syllabus, handlers)
        : await api.createSubject({ file: syllabus, name, code, semester, examDate }, handlers);

      if (!alive.current) return;
      setSubjectId(payload.subject.id);
      if (!payload.document) {
        throw new ApiError(
          'processing_failed',
          'The server received the file but did not create a document record. Check the backend log and retry.',
          502,
          true
        );
      }
      setStage(2);
      setStageMessage('Upload complete. Opening the document.');
      await follow(payload.subject.id, payload.document.id);
    } catch (caught) {
      if (!alive.current) return;
      setError(errorMessage(caught));
      setPhase('error');
      setBusy(false);
      return;
    }

    if (alive.current) setBusy(false);
  };

  const backToForm = () => {
    setPhase('form');
    setBusy(false);
    setError('');
    setStage(1);
    setProgress(0);
    setStageMessage('');
  };

  const startOver = async () => {
    if (busy) return;
    if (subjectId) {
      try {
        await api.deleteSubject(subjectId);
      } catch {
        // The unsaved subject can still be discarded locally.
      }
    }
    setSubjectId(null);
    backToForm();
  };

  if (phase !== 'form') {
    return (
      <div className="page add-page">
        <div className="panel process-panel">
          <p className="eyebrow">{phase === 'error' ? 'Stopped' : 'Reading your syllabus'}</p>
          <h1 className="display">
            {phase === 'error' ? 'This syllabus needs another try.' : 'Building your syllabus.'}
          </h1>
          <p className="page-sub">
            {syllabus ? `${syllabus.name} · ${formatSize(syllabus.size)}` : 'No file attached'}
            {name.trim() ? ` · ${name.trim()}` : ''}
            {` · ${semester}`}
          </p>

          <div className="process-list">
            {STAGES.map((item) => {
              const stateClass =
                phase === 'error'
                  ? item.number < stage
                    ? 'done'
                    : item.number === stage
                      ? 'active'
                      : 'pending'
                  : item.number < stage
                    ? 'done'
                    : item.number === stage
                      ? 'active'
                      : 'pending';
              return (
                <div className={`process-row ${stateClass}`} key={item.number}>
                  <span className="process-mark">{String(item.number).padStart(2, '0')}</span>
                  <span className="process-label">
                    {item.label}
                    <span className="process-hint">{item.hint}</span>
                  </span>
                  <span className="process-state">
                    {stateClass === 'done'
                      ? 'Complete'
                      : stateClass === 'active'
                        ? phase === 'error'
                          ? 'Stopped'
                          : 'In progress'
                        : 'Waiting'}
                  </span>
                </div>
              );
            })}
          </div>

          <div
            className={`process-bar ${
              phase === 'error' ? 'stopped' : stage === 1 ? '' : 'indeterminate'
            }`}
          >
            {stage === 1 && phase !== 'error' ? <span style={{ width: `${progress}%` }} /> : <span />}
          </div>

          <p className="process-note">
            {phase === 'error'
              ? 'The analysis stopped before the syllabus was saved.'
              : stage === 1
                ? `${progress}% of the file uploaded`
                : stageMessage || 'Working...'}
          </p>

          {phase === 'error' ? (
            <>
              <p className="form-error">{error}</p>
              <div className="process-actions">
                {subjectId ? (
                  <button type="button" className="btn ghost" onClick={() => void startOver()} disabled={busy}>
                    Start over
                  </button>
                ) : (
                  <button type="button" className="btn ghost" onClick={backToForm} disabled={busy}>
                    Back to the form
                  </button>
                )}
                <button type="button" className="btn primary" onClick={() => void start()} disabled={busy}>
                  Retry analysis
                </button>
              </div>
              <p className="fine-print">
                If the PDF is scanned, the backend needs Tesseract installed for OCR. Corrupted or password-protected
                files cannot be read — export a fresh copy and try again.
              </p>
            </>
          ) : (
            <p className="fine-print">
              Your PDF is processed by the SEMAURA backend on this machine. When an AI key is configured, only the
              extracted text is sent to that provider — never the file itself.
            </p>
          )}
        </div>
      </div>
    );
  }

  return (
    <div className="page add-page">
      <header className="page-head">
        <p className="eyebrow">New subject</p>
        <div className="head-row">
          <div>
            <h1 className="display">Let’s prepare for your exam.</h1>
            <p className="page-sub">Upload your syllabus. We’ll organize everything for you.</p>
          </div>
          <Link className="btn ghost" to="/subjects">
            Back to subjects
          </Link>
        </div>
      </header>

      <div className="add-layout">
        <div className="panel panel-pad add-form">
          <div className="field-row">
            <label className="field">
              <span className="label">Subject name (optional)</span>
              <input
                className="input"
                value={name}
                onChange={(event) => setName(event.target.value)}
                placeholder="Leave blank and SEMAURA will read it"
              />
            </label>
            <label className="field">
              <span className="label">Subject code (optional)</span>
              <input
                className="input"
                value={code}
                onChange={(event) => setCode(event.target.value)}
                placeholder="Read from the PDF when present"
              />
            </label>
          </div>

          <div className="field-row">
            <label className="field">
              <span className="label">Semester</span>
              <select className="input select" value={semester} onChange={(event) => setSemester(event.target.value)}>
                {SEMESTERS.map((item) => (
                  <option key={item} value={item}>
                    {item}
                  </option>
                ))}
              </select>
            </label>
            <label className="field">
              <span className="label">Examination date (optional)</span>
              <input
                className="input"
                type="date"
                min={isoLocal()}
                value={examDate}
                onChange={(event) => setExamDate(event.target.value)}
              />
            </label>
          </div>

          <div className="field">
            <span className="label">Syllabus</span>
            <label
              className={`drop ${dragging ? 'dragging' : ''} ${syllabus ? 'filled' : ''}`}
              onDragOver={(event) => {
                event.preventDefault();
                setDragging(true);
              }}
              onDragLeave={() => setDragging(false)}
              onDrop={(event) => {
                event.preventDefault();
                setDragging(false);
                chooseSyllabus(event.dataTransfer.files?.[0]);
              }}
            >
              <input
                type="file"
                accept="application/pdf,.pdf"
                onChange={(event) => {
                  chooseSyllabus(event.target.files?.[0]);
                  event.target.value = '';
                }}
              />
              <span className="drop-title">{syllabus ? 'Syllabus attached' : 'Drop your syllabus here'}</span>
              <span className="drop-copy">
                {syllabus
                  ? `${syllabus.name} · ${formatSize(syllabus.size)}`
                  : 'PDF only · up to 25 MB · text or scanned pages with OCR enabled'}
              </span>
              <span className="drop-action">{syllabus ? 'Replace file' : 'Choose PDF'}</span>
            </label>
            {syllabus ? (
              <button
                type="button"
                className="text-btn"
                onClick={(event) => {
                  event.preventDefault();
                  setSyllabus(null);
                }}
              >
                Remove syllabus
              </button>
            ) : null}
          </div>

          <div className="field-row optional-row">
            <label className={`drop small ${notes ? 'filled' : ''}`}>
              <input
                type="file"
                accept=".pdf,.doc,.docx,.txt"
                onChange={(event) => {
                  const picked = event.target.files?.[0];
                  if (picked) setNotes(picked);
                  event.target.value = '';
                }}
              />
              <span className="drop-title">Notes · optional</span>
              <span className="drop-copy">{notes ? notes.name : 'Class notes, if you have them'}</span>
              <span className="drop-action">{notes ? 'Replace file' : 'Browse'}</span>
            </label>
            <label className={`drop small ${papers ? 'filled' : ''}`}>
              <input
                type="file"
                accept=".pdf,.doc,.docx,.txt"
                onChange={(event) => {
                  const picked = event.target.files?.[0];
                  if (picked) setPapers(picked);
                  event.target.value = '';
                }}
              />
              <span className="drop-title">Previous papers · optional</span>
              <span className="drop-copy">{papers ? papers.name : 'Past question papers'}</span>
              <span className="drop-action">{papers ? 'Replace file' : 'Browse'}</span>
            </label>
          </div>

          {error ? <p className="form-error">{error}</p> : null}

          <div className="form-foot">
            <p className="fine-print">
              A syllabus is enough. Notes and question papers stay optional. Analysis runs on the SEMAURA backend at
              127.0.0.1:5000 — start it before uploading.
            </p>
            <button type="button" className="btn primary" onClick={() => void start()} disabled={busy}>
              Read my syllabus
            </button>
          </div>
        </div>

        <aside className="panel panel-pad add-aside">
          <p className="label">What happens next</p>
          <ol className="tight-steps">
            <li>
              <strong>Your syllabus is read.</strong>
              <span>Text is extracted page by page, with OCR for scans.</span>
            </li>
            <li>
              <strong>Units and topics are identified.</strong>
              <span>Only wording found in the document is used, and doubts are flagged.</span>
            </li>
            <li>
              <strong>Everything becomes studyable.</strong>
              <span>You can correct any unit or topic in the Syllabus Explorer.</span>
            </li>
          </ol>
          <div className="aside-note">
            <p className="label">Optional extras</p>
            <p>
              Notes and previous papers can be added later. Nothing is required beyond the syllabus PDF.
            </p>
          </div>
        </aside>
      </div>
    </div>
  );
}
