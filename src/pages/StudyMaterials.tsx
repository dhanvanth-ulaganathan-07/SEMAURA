import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { Bar } from '../components/UI';
import {
  ApiError,
  MATERIAL_ACCEPT,
  MAX_MATERIAL_BYTES,
  MAX_MATERIAL_MB,
  api,
} from '../lib/api';
import { useStore } from '../lib/store';
import type { StudyMaterial, StudyMaterialType } from '../lib/types';

const TYPE_LABELS: Record<StudyMaterialType, string> = {
  pdf: 'PDF',
  docx: 'DOCX',
  txt: 'TXT',
};

const STATUS_LABELS: Record<StudyMaterial['status'], string> = {
  ready: 'Ready',
  failed: 'Needs attention',
  processing: 'Processing',
};

function formatSize(bytes: number) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function formatStamp(iso: string) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return 'Just now';
  return date.toLocaleString('en-GB', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

function errorMessage(error: unknown, fallback: string) {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error) return error.message;
  return fallback;
}

function fileTypeOf(name: string): StudyMaterialType | null {
  const lower = name.toLowerCase();
  if (lower.endsWith('.pdf')) return 'pdf';
  if (lower.endsWith('.docx')) return 'docx';
  if (lower.endsWith('.txt')) return 'txt';
  return null;
}

function unitText(material: StudyMaterial) {
  if (!material.unitId) return 'No unit';
  if (material.unitNumber && material.unitTitle) {
    return `Unit ${material.unitNumber} · ${material.unitTitle}`;
  }
  return material.unitTitle ?? 'Unit';
}

export default function StudyMaterials() {
  const { state } = useStore();

  const uploadable = useMemo(
    () => state.subjects.filter((subject) => subject.source === 'syllabus'),
    [state.subjects]
  );

  const [materials, setMaterials] = useState<StudyMaterial[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [loadError, setLoadError] = useState('');
  const [reloadToken, setReloadToken] = useState(0);

  const [queryText, setQueryText] = useState('');
  const [subjectFilter, setSubjectFilter] = useState('all');
  const [typeFilter, setTypeFilter] = useState<'all' | StudyMaterialType>('all');

  const [uploadSubjectId, setUploadSubjectId] = useState('');
  const [uploadUnitId, setUploadUnitId] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [progress, setProgress] = useState(0);
  const [uploadError, setUploadError] = useState('');
  const [uploadNotice, setUploadNotice] = useState('');
  const [notice, setNotice] = useState('');

  const [editingId, setEditingId] = useState<string | null>(null);
  const [editName, setEditName] = useState('');
  const [editUnit, setEditUnit] = useState('');
  const [editError, setEditError] = useState('');
  const [savingEdit, setSavingEdit] = useState(false);

  const [confirmId, setConfirmId] = useState<string | null>(null);
  const [deleteError, setDeleteError] = useState('');
  const [deletingId, setDeletingId] = useState<string | null>(null);

  const [preview, setPreview] = useState<StudyMaterial | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewMore, setPreviewMore] = useState(false);
  const [previewLoadingMore, setPreviewLoadingMore] = useState(false);

  const refresh = useCallback(() => {
    setReloadToken((value) => value + 1);
  }, []);

  useEffect(() => {
    let alive = true;
    const timer = window.setTimeout(
      () => {
        setRefreshing(true);
        api
          .listMaterials({
            subjectId: subjectFilter === 'all' ? undefined : subjectFilter,
            fileType: typeFilter === 'all' ? undefined : typeFilter,
            query: queryText,
          })
          .then((list) => {
            if (!alive) return;
            setMaterials(list);
            setLoadError('');
          })
          .catch((error: unknown) => {
            if (!alive) return;
            setLoadError(errorMessage(error, 'The study library could not be loaded.'));
          })
          .finally(() => {
            if (!alive) return;
            setLoading(false);
            setRefreshing(false);
          });
      },
      queryText.trim() ? 320 : 0
    );
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
  }, [queryText, subjectFilter, typeFilter, reloadToken]);

  useEffect(() => {
    if (!uploadable.length) {
      if (uploadSubjectId) setUploadSubjectId('');
      return;
    }
    if (!uploadable.some((subject) => subject.id === uploadSubjectId)) {
      setUploadSubjectId(uploadable[0].id);
    }
  }, [uploadable, uploadSubjectId]);

  useEffect(() => {
    setUploadUnitId('');
  }, [uploadSubjectId]);

  const uploadSubject = uploadable.find((subject) => subject.id === uploadSubjectId);
  const uploadUnits = uploadSubject?.units ?? [];

  const unitsFor = useCallback(
    (subjectId: string) =>
      state.subjects.find((subject) => subject.id === subjectId)?.units ?? [],
    [state.subjects]
  );

  const chooseFile = (picked?: File | null) => {
    if (!picked) return;
    if (!fileTypeOf(picked.name)) {
      setUploadError('Choose a PDF, DOCX or TXT document. Other formats are not read yet.');
      return;
    }
    if (picked.size === 0) {
      setUploadError('That file is empty. Choose the document you want to study.');
      return;
    }
    if (picked.size > MAX_MATERIAL_BYTES) {
      setUploadError(
        `That file is ${formatSize(picked.size)}. The limit is ${MAX_MATERIAL_MB} MB — split the document or upload a smaller export.`
      );
      return;
    }
    setFile(picked);
    setUploadError('');
    setUploadNotice('');
  };

  const upload = async () => {
    if (uploading) return;
    if (!uploadSubjectId) {
      setUploadError('Add a subject with its syllabus first — documents attach to a subject.');
      return;
    }
    if (!file) {
      setUploadError('Choose a PDF, DOCX or TXT document to upload.');
      return;
    }
    setUploading(true);
    setProgress(0);
    setUploadError('');
    setUploadNotice('');
    setNotice('');
    try {
      const material = await api.uploadMaterial(
        { file, subjectId: uploadSubjectId, unitId: uploadUnitId || undefined },
        { onProgress: (percent) => setProgress(percent) }
      );
      setFile(null);
      setProgress(100);
      refresh();
      if (material.status === 'failed') {
        setUploadError(
          material.error?.message ??
            'The document was saved, but its text could not be extracted.'
        );
      } else {
        setUploadNotice(`${material.name} was added. ${material.message}`);
      }
    } catch (error) {
      setUploadError(errorMessage(error, 'The document could not be uploaded.'));
    } finally {
      setUploading(false);
    }
  };

  const openPreview = async (material: StudyMaterial) => {
    setPreview({ ...material, preview: '', previewChars: 0 });
    setPreviewLoading(true);
    setPreviewMore(false);
    setNotice('');
    try {
      const detail = await api.getMaterial(material.id);
      setPreview(detail);
      setPreviewMore(detail.hasMoreText);
    } catch (error) {
      setLoadError(errorMessage(error, 'The document preview could not be loaded.'));
      setPreview(null);
    } finally {
      setPreviewLoading(false);
    }
  };

  const showMore = async () => {
    if (!preview || previewLoadingMore) return;
    const currentId = preview.id;
    const offset = preview.previewChars;
    setPreviewLoadingMore(true);
    try {
      const next = await api.getMaterialPreview(currentId, offset);
      setPreview((current) =>
        current && current.id === currentId
          ? {
              ...current,
              preview: current.preview + next.text,
              previewChars: current.previewChars + next.text.length,
              hasMoreText: next.hasMore,
            }
          : current
      );
      setPreviewMore(next.hasMore);
    } catch (error) {
      setLoadError(errorMessage(error, 'More of the extracted text could not be loaded.'));
    } finally {
      setPreviewLoadingMore(false);
    }
  };

  const startRename = (material: StudyMaterial) => {
    setEditingId(material.id);
    setEditName(material.name);
    setEditUnit(material.unitId ?? '');
    setEditError('');
    setConfirmId(null);
    setDeleteError('');
    setNotice('');
  };

  const saveEdit = async (material: StudyMaterial) => {
    const name = editName.trim();
    if (!name) {
      setEditError('The document name cannot be empty.');
      return;
    }
    const unitChanged = (material.unitId ?? '') !== editUnit;
    if (name === material.name && !unitChanged) {
      setEditingId(null);
      return;
    }
    setSavingEdit(true);
    setEditError('');
    try {
      const updated = await api.updateMaterial(material.id, {
        ...(name !== material.name ? { name } : {}),
        ...(unitChanged ? { unitId: editUnit || null } : {}),
      });
      setMaterials((current) =>
        current.map((item) => (item.id === updated.id ? updated : item))
      );
      setPreview((current) =>
        current && current.id === updated.id
          ? {
              ...current,
              name: updated.name,
              unitId: updated.unitId,
              unitNumber: updated.unitNumber,
              unitTitle: updated.unitTitle,
            }
          : current
      );
      setEditingId(null);
      setNotice('Document details updated.');
    } catch (error) {
      setEditError(errorMessage(error, 'The document could not be updated.'));
    } finally {
      setSavingEdit(false);
    }
  };

  const remove = async (material: StudyMaterial) => {
    setDeletingId(material.id);
    setDeleteError('');
    try {
      await api.deleteMaterial(material.id);
      setMaterials((current) => current.filter((item) => item.id !== material.id));
      setPreview((current) => (current && current.id === material.id ? null : current));
      setConfirmId(null);
      setNotice(`${material.name} was deleted.`);
    } catch (error) {
      setDeleteError(errorMessage(error, 'The document could not be deleted.'));
    } finally {
      setDeletingId(null);
    }
  };

  const filtersActive =
    queryText.trim().length > 0 || subjectFilter !== 'all' || typeFilter !== 'all';

  return (
    <div className="page">
      <header className="page-head">
        <p className="eyebrow">Study materials</p>
        <div className="head-row">
          <div>
            <h1 className="display">My Study Materials</h1>
            <p className="page-sub">
              Upload your notes, readings and handouts. SEMAURA reads the text on this machine and
              keeps every document beside the subject it belongs to.
            </p>
          </div>
          <Link className="btn ghost" to="/subjects">
            Open subjects
          </Link>
        </div>
      </header>

      <div className="materials-layout">
        <aside className="panel panel-pad materials-upload">
          <p className="label">Add a document</p>
          <h2 className="materials-upload-title">PDF, DOCX or TXT</h2>

          {uploadable.length === 0 ? (
            <p className="empty-note">
              Study materials attach to a subject created from its syllabus.{' '}
              <Link className="text-link" to="/subjects/new">
                Add a subject
              </Link>{' '}
              first, then upload documents here.
            </p>
          ) : (
            <>
              <label className="field">
                <span className="label">Subject</span>
                <select
                  className="input select"
                  value={uploadSubjectId}
                  onChange={(event) => setUploadSubjectId(event.target.value)}
                  disabled={uploading}
                >
                  {uploadable.map((subject) => (
                    <option key={subject.id} value={subject.id}>
                      {subject.code ? `${subject.code} · ${subject.name}` : subject.name}
                    </option>
                  ))}
                </select>
              </label>

              <label className="field">
                <span className="label">Unit (optional)</span>
                <select
                  className="input select"
                  value={uploadUnitId}
                  onChange={(event) => setUploadUnitId(event.target.value)}
                  disabled={uploading || uploadUnits.length === 0}
                >
                  <option value="">No unit</option>
                  {uploadUnits.map((unit) => (
                    <option key={unit.id} value={unit.id}>
                      {unit.number ? `Unit ${unit.number} · ${unit.title}` : unit.title}
                    </option>
                  ))}
                </select>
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
                  accept={MATERIAL_ACCEPT}
                  disabled={uploading}
                  onChange={(event) => {
                    chooseFile(event.target.files?.[0]);
                    event.target.value = '';
                  }}
                />
                <span className="drop-title">
                  {file ? 'Document attached' : 'Drop a document here'}
                </span>
                <span className="drop-copy">
                  {file
                    ? `${file.name} · ${formatSize(file.size)}`
                    : `PDF, DOCX or TXT · up to ${MAX_MATERIAL_MB} MB`}
                </span>
                <span className="drop-action">
                  {file ? 'Replace document' : 'Choose document'}
                </span>
              </label>

              {file ? (
                <button
                  type="button"
                  className="text-btn materials-replace"
                  onClick={() => setFile(null)}
                  disabled={uploading}
                >
                  Remove document
                </button>
              ) : null}

              {uploading ? (
                <div className="materials-progress">
                  <Bar value={progress} />
                  <p className="process-note">
                    {progress < 100 ? `${progress}% uploaded` : 'Reading the extracted text.'}
                  </p>
                </div>
              ) : null}

              {uploadError ? <p className="form-error">{uploadError}</p> : null}
              {uploadNotice ? <p className="save-notice">{uploadNotice}</p> : null}

              <button
                type="button"
                className="btn primary materials-upload-btn"
                onClick={() => void upload()}
                disabled={uploading || !file}
              >
                {uploading ? 'Uploading document' : 'Add to my materials'}
              </button>

              <p className="fine-print">
                Text is extracted on this machine with PyMuPDF, python-docx and a UTF-8 reader. No AI
                key is used for uploads.
              </p>
            </>
          )}
        </aside>

        <section className="materials-main">
          <div className="panel panel-pad materials-toolbar">
            <div className="materials-filters">
              <label className="field">
                <span className="label">Search</span>
                <input
                  className="input"
                  value={queryText}
                  onChange={(event) => setQueryText(event.target.value)}
                  placeholder="Search names and extracted text"
                />
              </label>
              <label className="field">
                <span className="label">Subject</span>
                <select
                  className="input select"
                  value={subjectFilter}
                  onChange={(event) => setSubjectFilter(event.target.value)}
                >
                  <option value="all">All subjects</option>
                  {uploadable.map((subject) => (
                    <option key={subject.id} value={subject.id}>
                      {subject.code ? `${subject.code} · ${subject.name}` : subject.name}
                    </option>
                  ))}
                </select>
              </label>
              <label className="field">
                <span className="label">File type</span>
                <select
                  className="input select"
                  value={typeFilter}
                  onChange={(event) =>
                    setTypeFilter(event.target.value as 'all' | StudyMaterialType)
                  }
                >
                  <option value="all">All types</option>
                  <option value="pdf">PDF</option>
                  <option value="docx">DOCX</option>
                  <option value="txt">TXT</option>
                </select>
              </label>
            </div>
            <p className="muted-small materials-count">
              {materials.length} {materials.length === 1 ? 'document' : 'documents'}
              {refreshing ? ' · updating' : ''}
            </p>
          </div>

          {notice ? <p className="save-notice materials-notice">{notice}</p> : null}

          {loadError ? (
            <div className="panel panel-pad materials-notice">
              <p className="form-error">{loadError}</p>
              <button type="button" className="btn ghost sm" onClick={refresh}>
                Try again
              </button>
            </div>
          ) : null}

          {loading ? (
            <p className="empty-note materials-loading">Loading your materials.</p>
          ) : materials.length === 0 ? (
            <div className="panel panel-pad materials-empty">
              <p className="empty-note">
                {filtersActive
                  ? 'No documents match this search. Clear the filters to see everything.'
                  : 'No documents yet. Upload your first PDF, DOCX or TXT and it will appear here.'}
              </p>
              {filtersActive ? (
                <button
                  type="button"
                  className="btn ghost sm"
                  onClick={() => {
                    setQueryText('');
                    setSubjectFilter('all');
                    setTypeFilter('all');
                  }}
                >
                  Clear filters
                </button>
              ) : null}
            </div>
          ) : (
            <div className="materials-list">
              {materials.map((material) => (
                <article className="panel material-row" key={material.id}>
                  <div className="material-row-main">
                    <div className="material-row-head">
                      <h3>{material.name}</h3>
                      <span className={`material-status ${material.status}`}>
                        {STATUS_LABELS[material.status]}
                      </span>
                    </div>
                    <p className="material-meta">
                      <span className="material-type">{TYPE_LABELS[material.fileType]}</span>
                      <span>{material.subjectName}</span>
                      <span>{unitText(material)}</span>
                      <span>{formatStamp(material.createdAt)}</span>
                      <span>{formatSize(material.size)}</span>
                      <span>
                        {material.textChars > 0
                          ? `${material.textChars.toLocaleString('en-GB')} characters`
                          : 'No text extracted'}
                      </span>
                    </p>
                    {material.status === 'failed' ? (
                      <p className="material-error">
                        {material.error?.message ?? material.message}
                      </p>
                    ) : null}
                    {material.warnings.length > 0 ? (
                      <p className="muted-small material-warning">{material.warnings[0]}</p>
                    ) : null}
                  </div>

                  <div className="material-actions">
                    <button
                      type="button"
                      className="btn ghost sm"
                      onClick={() => void openPreview(material)}
                    >
                      Preview
                    </button>
                    <button
                      type="button"
                      className="btn ghost sm"
                      onClick={() => startRename(material)}
                    >
                      Rename
                    </button>
                    <a className="btn ghost sm" href={api.materialFileUrl(material.id, true)}>
                      Download
                    </a>
                    <button
                      type="button"
                      className="btn ghost sm material-delete"
                      onClick={() => {
                        setConfirmId(material.id);
                        setDeleteError('');
                      }}
                    >
                      Delete
                    </button>
                  </div>

                  {editingId === material.id ? (
                    <form
                      className="material-edit"
                      onSubmit={(event) => {
                        event.preventDefault();
                        void saveEdit(material);
                      }}
                    >
                      <label className="field">
                        <span className="label">Document name</span>
                        <input
                          className="input"
                          value={editName}
                          onChange={(event) => setEditName(event.target.value)}
                          autoFocus
                        />
                      </label>
                      <label className="field">
                        <span className="label">Unit</span>
                        <select
                          className="input select"
                          value={editUnit}
                          onChange={(event) => setEditUnit(event.target.value)}
                        >
                          <option value="">No unit</option>
                          {unitsFor(material.subjectId).map((unit) => (
                            <option key={unit.id} value={unit.id}>
                              {unit.number ? `Unit ${unit.number} · ${unit.title}` : unit.title}
                            </option>
                          ))}
                        </select>
                      </label>
                      {editError ? <p className="form-error">{editError}</p> : null}
                      <div className="material-edit-actions">
                        <button
                          type="button"
                          className="btn ghost sm"
                          onClick={() => setEditingId(null)}
                          disabled={savingEdit}
                        >
                          Cancel
                        </button>
                        <button type="submit" className="btn primary sm" disabled={savingEdit}>
                          {savingEdit ? 'Saving' : 'Save changes'}
                        </button>
                      </div>
                    </form>
                  ) : null}

                  {confirmId === material.id ? (
                    <div className="material-confirm">
                      <p>
                        Delete “{material.name}”? The uploaded file and its extracted text are
                        removed from SEMAURA.
                      </p>
                      {deleteError ? <p className="form-error">{deleteError}</p> : null}
                      <div className="material-edit-actions">
                        <button
                          type="button"
                          className="btn ghost sm"
                          onClick={() => setConfirmId(null)}
                          disabled={deletingId === material.id}
                        >
                          Keep document
                        </button>
                        <button
                          type="button"
                          className="btn primary sm"
                          onClick={() => void remove(material)}
                          disabled={deletingId === material.id}
                        >
                          {deletingId === material.id ? 'Deleting' : 'Delete document'}
                        </button>
                      </div>
                    </div>
                  ) : null}
                </article>
              ))}
            </div>
          )}

          {preview ? (
            <section className="panel panel-pad material-preview">
              <div className="material-preview-head">
                <div>
                  <p className="label">Preview</p>
                  <h2 className="panel-title">{preview.name}</h2>
                  <p className="muted-small">
                    {TYPE_LABELS[preview.fileType]} · {preview.subjectName} ·{' '}
                    {unitText(preview)} · {preview.textChars.toLocaleString('en-GB')} characters
                  </p>
                </div>
                <div className="material-preview-actions">
                  <a
                    className="btn ghost sm"
                    href={api.materialFileUrl(preview.id)}
                    target="_blank"
                    rel="noreferrer"
                  >
                    Open original
                  </a>
                  <button
                    type="button"
                    className="btn ghost sm"
                    onClick={() => setPreview(null)}
                  >
                    Close preview
                  </button>
                </div>
              </div>

              {previewLoading ? (
                <p className="empty-note">Reading the extracted text.</p>
              ) : preview.status === 'failed' ? (
                <p className="material-error">
                  {preview.error?.message ?? 'No readable text was found in this document.'}
                </p>
              ) : preview.preview ? (
                <div className="material-text" tabIndex={0}>
                  {preview.preview}
                </div>
              ) : (
                <p className="empty-note">No extracted text is stored for this document.</p>
              )}

              {previewMore && !previewLoading ? (
                <button
                  type="button"
                  className="btn ghost sm material-more"
                  onClick={() => void showMore()}
                  disabled={previewLoadingMore}
                >
                  {previewLoadingMore ? 'Reading more' : 'Show more text'}
                </button>
              ) : null}
            </section>
          ) : null}
        </section>
      </div>
    </div>
  );
}
