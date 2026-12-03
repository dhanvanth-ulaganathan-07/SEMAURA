import { useEffect, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { Bar, StatusPicker } from '../components/UI';
import { api, payloadToSubject } from '../lib/api';
import { useStore } from '../lib/store';
import type { TopicStatus, Unit } from '../lib/types';
import {
  examCountdown,
  formatDate,
  nextTopic,
  plural,
  ROMAN,
  subjectCounts,
  subjectProgress,
  uid,
} from '../lib/utils';

function unitLabel(unit: Unit, index: number) {
  const number = unit.number ?? index + 1;
  return `Unit ${ROMAN[number - 1] ?? number}`;
}

function cloneUnits(units: Unit[]): Unit[] {
  return units.map((unit) => ({
    ...unit,
    topics: unit.topics.map((topic) => ({ ...topic, subtopics: [...topic.subtopics] })),
  }));
}

export default function Syllabus() {
  const { subjectId } = useParams();
  const { state, setTopicStatus, upsertSubject } = useStore();
  const subject = state.subjects.find((item) => item.id === subjectId);

  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState('');
  const [collapsed, setCollapsed] = useState<Record<string, boolean>>({});
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState<Unit[] | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState('');
  const [notice, setNotice] = useState('');
  const [notesOpen, setNotesOpen] = useState(false);
  const [docBusy, setDocBusy] = useState('');
  const [docError, setDocError] = useState('');
  const [confirmRemove, setConfirmRemove] = useState(false);
  const replaceInput = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    setEditing(false);
    setDraft(null);
    setCollapsed({});
    setSaveError('');
    setNotice('');
  }, [subjectId]);

  useEffect(() => {
    if (!subject || subject.source !== 'syllabus') return;
    let cancelled = false;
    setLoading(true);
    api
      .getSyllabus(subject.id)
      .then((payload) => {
        if (cancelled) return;
        upsertSubject(payloadToSubject(payload));
        setLoadError('');
      })
      .catch((error: unknown) => {
        if (cancelled) return;
        setLoadError(error instanceof Error ? error.message : 'The saved syllabus could not be loaded.');
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [subject?.id, subject?.source, upsertSubject]);

  if (!subject) {
    return (
      <div className="page">
        <div className="panel panel-pad">
          <h1 className="display">Subject not found.</h1>
          <p className="page-sub">This subject is not in your library. It may have been removed from this browser.</p>
          <Link className="btn primary" to="/subjects">
            Back to my subjects
          </Link>
        </div>
      </div>
    );
  }

  const info = subject.syllabus;
  const isReal = subject.source === 'syllabus';
  const units = editing && draft ? draft : subject.units;
  const percent = subjectProgress(subject);
  const counts = subjectCounts(subject);
  const countdown = examCountdown(subject.examDate);
  const resume = nextTopic(subject);

  const beginEdit = () => {
    setDraft(cloneUnits(subject.units));
    setEditing(true);
    setCollapsed({});
    setSaveError('');
    setNotice('');
  };

  const cancelEdit = () => {
    setEditing(false);
    setDraft(null);
    setSaveError('');
  };

  const editUnitTitle = (unitIndex: number, title: string) => {
    setDraft((prev) =>
      prev ? prev.map((unit, index) => (index === unitIndex ? { ...unit, title } : unit)) : prev
    );
  };

  const editTopicTitle = (unitIndex: number, topicIndex: number, title: string) => {
    setDraft((prev) =>
      prev
        ? prev.map((unit, index) =>
            index === unitIndex
              ? {
                  ...unit,
                  topics: unit.topics.map((topic, position) =>
                    position === topicIndex ? { ...topic, title } : topic
                  ),
                }
              : unit
          )
        : prev
    );
  };

  const addTopic = (unitIndex: number) => {
    setDraft((prev) =>
      prev
        ? prev.map((unit, index) =>
            index === unitIndex
              ? {
                  ...unit,
                  topics: [
                    ...unit.topics,
                    { id: uid('new'), title: '', subtopics: [], status: 'not-started' },
                  ],
                }
              : unit
          )
        : prev
    );
  };

  const removeTopic = (unitIndex: number, topicIndex: number) => {
    setDraft((prev) =>
      prev
        ? prev.map((unit, index) =>
            index === unitIndex
              ? { ...unit, topics: unit.topics.filter((_, position) => position !== topicIndex) }
              : unit
          )
        : prev
    );
  };

  const save = async () => {
    if (!draft) return;
    const cleaned = draft.map((unit, index) => ({
      ...unit,
      number: unit.number ?? index + 1,
      title: unit.title.trim(),
      topics: unit.topics.map((topic) => ({ ...topic, title: topic.title.trim() })),
    }));
    if (cleaned.some((unit) => !unit.title)) {
      setSaveError('Every unit needs a title before saving.');
      return;
    }
    if (cleaned.some((unit) => unit.topics.some((topic) => !topic.title))) {
      setSaveError('Give every topic a name, or remove the empty row, before saving.');
      return;
    }
    setSaving(true);
    setSaveError('');
    try {
      const payload = await api.saveSyllabus(subject.id, cleaned);
      upsertSubject(payloadToSubject(payload));
      setEditing(false);
      setDraft(null);
      setNotice('Saved. The syllabus and your dashboard now use these units and topics.');
    } catch (error) {
      setSaveError(error instanceof Error ? error.message : 'The changes could not be saved.');
    } finally {
      setSaving(false);
    }
  };

  const changeStatus = (topicId: string, status: TopicStatus) => {
    setTopicStatus(subject.id, topicId, status);
  };

  const replaceDocument = async (file: File) => {
    if (!subject) return;
    if (!file.name.toLowerCase().endsWith('.pdf')) {
      setDocError('Only PDF files are accepted.');
      return;
    }
    setDocError('');
    setDocBusy('Uploading the replacement PDF.');
    try {
      const payload = await api.uploadSyllabus(subject.id, file, {
        onProgress: (percent) => setDocBusy(`Uploading the replacement PDF — ${percent}%`),
      });
      const documentId = payload.document?.id;
      if (!documentId) throw new Error('The server did not return a document for this upload.');
      const deadline = Date.now() + 5 * 60 * 1000;
      for (;;) {
        const status = await api.getStatus(documentId);
        setDocBusy(status.message || status.stageLabel);
        if (status.status === 'failed') {
          throw new Error(status.error?.message ?? 'The replacement PDF could not be processed.');
        }
        if (status.status === 'ready') break;
        if (Date.now() > deadline) throw new Error('The replacement is taking longer than expected.');
        await new Promise((resolve) => window.setTimeout(resolve, 1200));
      }
      const full = await api.getSyllabus(subject.id);
      upsertSubject(payloadToSubject(full));
      setDocBusy('');
      setNotice('The replacement PDF was read and the syllabus was rebuilt from it.');
    } catch (error) {
      setDocBusy('');
      setDocError(error instanceof Error ? error.message : 'The PDF could not be replaced.');
    }
  };

  const removeDocument = async () => {
    if (!subject || !info) return;
    setDocError('');
    setDocBusy('Removing the document and its extracted structure.');
    try {
      await api.deleteDocument(info.documentId);
      const full = await api.getSyllabus(subject.id);
      upsertSubject(payloadToSubject(full));
      setConfirmRemove(false);
      setDocBusy('');
      setNotice('The PDF and its units were removed. Upload another syllabus to rebuild this subject.');
    } catch (error) {
      setDocBusy('');
      setDocError(error instanceof Error ? error.message : 'The document could not be removed.');
    }
  };

  return (
    <div className="page">
      <Link className="back-link" to="/subjects">
        Back to my subjects
      </Link>

      <header className="panel syl-head">
        <div className="syl-head-main">
          <p className="eyebrow">
            {subject.code} · {subject.semester} · {plural(counts.units, 'unit')}
          </p>
          <h1 className="display">{subject.name}</h1>
          <div className="syl-meta">
            <span>{plural(counts.topics, 'topic')}</span>
            <span>{counts.completed} completed</span>
            <span>{counts.learning} in progress</span>
            <span className={countdown.days !== null && countdown.days <= 7 && countdown.days >= 0 ? 'urgent' : ''}>
              {subject.examDate ? `Exam ${formatDate(subject.examDate)} · ${countdown.label}` : 'No exam date set'}
            </span>
          </div>
          <div className="syl-actions">
            {isReal && !editing ? (
              <button type="button" className="btn ghost sm" onClick={beginEdit} disabled={!info}>
                Edit syllabus
              </button>
            ) : null}
            {editing ? (
              <>
                <button type="button" className="btn ghost sm" onClick={cancelEdit} disabled={saving}>
                  Cancel
                </button>
                <button type="button" className="btn primary sm" onClick={() => void save()} disabled={saving}>
                  {saving ? 'Saving...' : 'Save changes'}
                </button>
              </>
            ) : null}
            {info?.requiresVerification && !editing ? <span className="check-tag">Needs review</span> : null}
          </div>
        </div>
        <div className="syl-progress">
          <p className="syl-percent">{percent}%</p>
          <p className="label">Syllabus complete</p>
          <Bar value={percent} />
          <p className="stat-note">
            {counts.unitsComplete} of {plural(counts.units, 'unit')} fully complete
          </p>
          {resume ? (
            <Link className="btn ghost sm" to={`/workspace/${subject.id}/${resume.topic.id}`}>
              Resume studying
            </Link>
          ) : null}
        </div>
      </header>

      {info ? (
        <section className="panel panel-pad doc-strip" aria-label="Uploaded syllabus details">
          <div>
            <p className="label">Uploaded syllabus</p>
            <p className="doc-name">{info.filename}</p>
            <p className="muted-small">
              {info.pageCount ? plural(info.pageCount, 'page') : 'Page count unavailable'} ·{' '}
              {info.parser === 'llm' ? 'AI analysis' : 'Local text analysis'}
              {info.ocrUsed ? ' · OCR used' : ''}
              {info.needsOcr && !info.ocrUsed ? ' · no text layer detected' : ''}
            </p>
          </div>
          <div>
            {info.requiresVerification ? (
              <p className="verify-note">
                Review needed — compare the units and topics below with your PDF and correct anything that looks wrong.
                Every change you save is stored on the server.
              </p>
            ) : (
              <p className="muted-small">
                Every unit and topic was matched against the text in your document.
              </p>
            )}
            {info.warnings.length ? (
              <>
                <button
                  type="button"
                  className="text-btn"
                  onClick={() => setNotesOpen((open) => !open)}
                  aria-expanded={notesOpen}
                >
                  {notesOpen ? 'Hide extraction notes' : `Show extraction notes (${info.warnings.length})`}
                </button>
                {notesOpen ? (
                  <ul className="doc-warnings">
                    {info.warnings.map((warning, index) => (
                      <li key={index}>{warning}</li>
                    ))}
                  </ul>
                ) : null}
              </>
            ) : null}
          </div>

          <div className="doc-manage">
            <input
              ref={replaceInput}
              type="file"
              accept="application/pdf,.pdf"
              className="doc-file-input"
              onChange={(event) => {
                const file = event.target.files?.[0];
                event.target.value = '';
                if (file) void replaceDocument(file);
              }}
            />
            <div className="doc-actions">
              <button
                type="button"
                className="btn ghost sm"
                onClick={() => replaceInput.current?.click()}
                disabled={Boolean(docBusy)}
              >
                Replace PDF
              </button>
              <button
                type="button"
                className="btn ghost sm"
                onClick={() => setConfirmRemove(true)}
                disabled={Boolean(docBusy)}
              >
                Remove document
              </button>
              {docBusy ? <span className="muted-small">{docBusy}</span> : null}
            </div>
            {confirmRemove ? (
              <div className="doc-confirm">
                <p className="muted-small">
                  Remove this PDF from the server? Its units, topics and their statuses will be deleted.
                </p>
                <div className="edit-actions">
                  <button type="button" className="btn ghost sm" onClick={() => setConfirmRemove(false)}>
                    Keep document
                  </button>
                  <button type="button" className="btn primary sm" onClick={() => void removeDocument()}>
                    Remove PDF and units
                  </button>
                </div>
              </div>
            ) : null}
            {docError ? <p className="form-error">{docError}</p> : null}
          </div>
        </section>
      ) : null}

      {isReal && !info ? (
        <div className="panel panel-pad">
          <p className="muted">No syllabus document is attached to this subject. Upload the PDF again to rebuild its units.</p>
          <Link className="btn primary sm" to="/subjects/new">
            Upload a syllabus
          </Link>
        </div>
      ) : null}

      {!isReal ? (
        <p className="fine-print demo-note">
          Demonstration syllabus. Upload a real PDF from My Subjects to extract and edit your university’s units.
        </p>
      ) : null}

      {info && (info.objectives.length || info.outcomes.length || info.referenceBooks.length) ? (
        <section className="panel panel-pad course-panel">
          <p className="label">Read from the document</p>
          <div className="course-grid">
            {[
              { title: 'Course objectives', items: info.objectives },
              { title: 'Course outcomes', items: info.outcomes },
              { title: 'Text books and references', items: info.referenceBooks },
            ]
              .filter((column) => column.items.length)
              .map((column) => (
                <div className="course-col" key={column.title}>
                  <h3>{column.title}</h3>
                  <ul>
                    {column.items.map((item, index) => (
                      <li key={index}>{item}</li>
                    ))}
                  </ul>
                </div>
              ))}
          </div>
        </section>
      ) : null}

      {loading && !info ? <p className="process-note">Refreshing the saved structure...</p> : null}
      {loadError ? <p className="form-error">{loadError}</p> : null}
      {saveError ? <p className="form-error">{saveError}</p> : null}
      {notice ? <p className="save-notice">{notice}</p> : null}

      {editing ? (
        <div className="panel panel-pad edit-bar">
          <p>
            Editing the extracted syllabus. Unit numbering is preserved; renamed items save to the backend.
          </p>
          <div className="edit-actions">
            <button type="button" className="btn ghost sm" onClick={cancelEdit} disabled={saving}>
              Cancel
            </button>
            <button type="button" className="btn primary sm" onClick={() => void save()} disabled={saving}>
              {saving ? 'Saving...' : 'Save changes'}
            </button>
          </div>
        </div>
      ) : null}

      <section className="unit-stack">
        {units.map((unit, unitIndex) => {
          const isCollapsed = collapsed[unit.id];
          const unitTotal = unit.topics.length;
          const unitDone = unit.topics.filter((topic) => topic.status === 'completed').length;
          const unitPercent = unitTotal ? Math.round((unitDone / unitTotal) * 100) : 0;
          return (
            <article className="panel unit-card" key={unit.id}>
              <div className="unit-head">
                <div className="unit-head-main">
                  <span className="unit-label">
                    {unitLabel(unit, unitIndex)}
                    {unit.number && unit.number !== unitIndex + 1 ? ' · numbering preserved' : ''}
                  </span>
                  {editing ? (
                    <input
                      className="input unit-title-input"
                      value={unit.title}
                      onChange={(event) => editUnitTitle(unitIndex, event.target.value)}
                      aria-label={`Title for ${unitLabel(unit, unitIndex)}`}
                      placeholder="Unit title"
                    />
                  ) : (
                    <h2>
                      {unit.title} {unit.needsReview ? <span className="check-tag">Check title</span> : null}
                    </h2>
                  )}
                </div>
                <div className="unit-head-side">
                  <span className="muted-small">
                    {unitDone} / {unitTotal} topics
                  </span>
                  <div className="unit-bar">
                    <Bar value={unitPercent} tone={unitPercent === 100 ? 'ok' : 'violet'} />
                    <span>{unitPercent}%</span>
                  </div>
                  <button
                    type="button"
                    className="text-btn"
                    onClick={() => setCollapsed((prev) => ({ ...prev, [unit.id]: !prev[unit.id] }))}
                    aria-expanded={!isCollapsed}
                  >
                    {isCollapsed ? 'Expand unit' : 'Collapse unit'}
                  </button>
                </div>
              </div>

              {!isCollapsed ? (
                <div className="topic-list">
                  {unit.topics.length === 0 ? (
                    <p className="empty-note">
                      No topics in this unit yet.{editing ? ' Add the first one below.' : ''}
                    </p>
                  ) : null}

                  {unit.topics.map((topic, topicIndex) => (
                    <div className={`topic-row ${topic.status}`} key={topic.id}>
                      {editing ? (
                        <div className="topic-edit">
                          <span className="topic-index">{String(topicIndex + 1).padStart(2, '0')}</span>
                          <div className="topic-edit-main">
                            <input
                              className="input"
                              value={topic.title}
                              onChange={(event) => editTopicTitle(unitIndex, topicIndex, event.target.value)}
                              aria-label={`Topic ${topicIndex + 1} in ${unitLabel(unit, unitIndex)}`}
                              placeholder="Topic name"
                            />
                            {topic.subtopics.length ? (
                              <span className="subtopics">{topic.subtopics.join('  ·  ')}</span>
                            ) : null}
                          </div>
                          <button
                            type="button"
                            className="text-btn danger"
                            onClick={() => removeTopic(unitIndex, topicIndex)}
                          >
                            Remove
                          </button>
                        </div>
                      ) : (
                        <>
                          <Link className="topic-main" to={`/workspace/${subject.id}/${topic.id}`}>
                            <span className="topic-index">{String(topicIndex + 1).padStart(2, '0')}</span>
                            <span className="topic-text">
                              <span className="topic-title">
                                {topic.title} {topic.needsReview ? <span className="check-tag">Check</span> : null}
                              </span>
                              {topic.subtopics.length ? (
                                <span className="subtopics">{topic.subtopics.join('  ·  ')}</span>
                              ) : null}
                            </span>
                          </Link>
                          <div className="topic-side">
                            <StatusPicker
                              value={topic.status}
                              compact
                              onChange={(status) => changeStatus(topic.id, status)}
                            />
                            <Link className="btn ghost sm" to={`/workspace/${subject.id}/${topic.id}`}>
                              Study
                            </Link>
                          </div>
                        </>
                      )}
                    </div>
                  ))}

                  {editing ? (
                    <button type="button" className="text-btn add-topic" onClick={() => addTopic(unitIndex)}>
                      + Add topic
                    </button>
                  ) : null}
                </div>
              ) : null}
            </article>
          );
        })}
      </section>
    </div>
  );
}
