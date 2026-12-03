import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { Bar, SectionTitle } from '../components/UI';
import ContentBlocks from '../components/ContentBlocks';
import { useStore } from '../lib/store';
import { revisionContent, revisionTypeLabel } from '../lib/revisionContent';
import type { RevisionType } from '../lib/types';
import { formatDate } from '../lib/utils';

const FILTERS: { id: 'all' | RevisionType; label: string }[] = [
  { id: 'all', label: 'All material' },
  { id: 'summary', label: 'Last-minute summaries' },
  { id: 'formula', label: 'Formula sheets' },
  { id: 'definitions', label: 'Important definitions' },
  { id: 'keywords', label: 'Keyword maps' },
];

export default function Revision() {
  const { state, setRevised } = useStore();
  const [filter, setFilter] = useState<'all' | RevisionType>('all');
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const items = useMemo(
    () => (filter === 'all' ? state.revision : state.revision.filter((item) => item.type === filter)),
    [state.revision, filter]
  );

  const selected = state.revision.find((item) => item.id === (selectedId ?? items[0]?.id)) ?? items[0];
  const subject = selected ? state.subjects.find((item) => item.id === selected.subjectId) : undefined;
  const blocks = selected && subject ? revisionContent(subject, selected.type) : [];

  const revisedCount = state.revision.filter((item) => item.revised).length;
  const revisedPercent = state.revision.length ? Math.round((revisedCount / state.revision.length) * 100) : 0;
  const remaining = state.revision.filter((item) => !item.revised).slice(0, 4);
  const recentlyRevised = state.revision.filter((item) => item.revised).slice(0, 5);

  return (
    <div className="page">
      <header className="page-head">
        <p className="eyebrow">Revision centre</p>
        <div className="head-row">
          <div>
            <h1 className="display">Revision</h1>
            <p className="page-sub">Notes, formula sheets, definitions and keyword maps — written for the final pass.</p>
          </div>
          <div className="head-chip">
            <span className="label">Revised</span>
            <span className="head-chip-value">{revisedPercent}%</span>
          </div>
        </div>
      </header>

      <section className="final-revision panel">
        <div className="final-revision-main">
          <p className="eyebrow">Final pass</p>
          <h2>Your final revision</h2>
          <p className="page-sub">
            Everything you have marked as revised is safe to skim. What remains is ordered below — read the oldest sheet
            first.
          </p>
          <div className="final-progress">
            <Bar value={revisedPercent} tone="ok" />
            <span>
              {revisedCount} of {state.revision.length} sheets revised
            </span>
          </div>
        </div>
        <div className="final-list">
          {remaining.length ? (
            remaining.map((item) => {
              const itemSubject = state.subjects.find((entry) => entry.id === item.subjectId);
              return (
                <button
                  key={item.id}
                  type="button"
                  className="final-item"
                  onClick={() => {
                    setFilter('all');
                    setSelectedId(item.id);
                  }}
                >
                  <span className="final-item-main">
                    <span className="final-item-title">{item.title}</span>
                    <span className="muted-small">
                      {itemSubject?.name ?? 'Subject'} · {revisionTypeLabel(item.type)}
                    </span>
                  </span>
                  <span className="final-item-action">Read</span>
                </button>
              );
            })
          ) : (
            <p className="muted">Every sheet has been marked revised. Read them once more the night before.</p>
          )}
        </div>
      </section>

      <section className="revision-section">
        <SectionTitle eyebrow="Saved material" title="Revision library" aside={<span className="muted-small">{state.revision.length} sheets</span>} />
        <div className="filter-row" role="tablist" aria-label="Revision type">
          {FILTERS.map((entry) => {
            const count = entry.id === 'all' ? state.revision.length : state.revision.filter((item) => item.type === entry.id).length;
            return (
              <button
                key={entry.id}
                type="button"
                role="tab"
                aria-selected={filter === entry.id}
                className={`filter-chip ${filter === entry.id ? 'active' : ''}`}
                onClick={() => setFilter(entry.id)}
              >
                {entry.label}
                <span className="chip-count">{count}</span>
              </button>
            );
          })}
        </div>

        <div className="rev-layout">
          <div className="rev-list">
            {items.map((item) => {
              const itemSubject = state.subjects.find((entry) => entry.id === item.subjectId);
              return (
                <button
                  key={item.id}
                  type="button"
                  className={`rev-card ${selected?.id === item.id ? 'active' : ''}`}
                  onClick={() => setSelectedId(item.id)}
                >
                  <span className="rev-card-top">
                    <span className="label">{revisionTypeLabel(item.type)}</span>
                    <span className={`rev-status ${item.revised ? 'done' : ''}`}>{item.revised ? 'Revised' : 'To revise'}</span>
                  </span>
                  <span className="rev-card-title">{item.title}</span>
                  <span className="muted-small">
                    {itemSubject?.name ?? 'Subject'} · updated {formatDate(item.updatedAt)}
                  </span>
                </button>
              );
            })}
            {items.length === 0 ? <p className="muted">No sheets of this type yet.</p> : null}
          </div>

          <div className="rev-reader panel">
            {selected && subject ? (
              <>
                <div className="rev-reader-head">
                  <div>
                    <p className="eyebrow">
                      {revisionTypeLabel(selected.type)} · {subject.code}
                    </p>
                    <h2>{selected.title}</h2>
                    <p className="muted-small">
                      {subject.name} · {subject.semester} · updated {formatDate(selected.updatedAt)}
                    </p>
                  </div>
                  <div className="rev-reader-actions">
                    <button
                      type="button"
                      className={`btn ${selected.revised ? 'ghost' : 'primary'} sm`}
                      onClick={() => setRevised(selected.id, !selected.revised)}
                    >
                      {selected.revised ? 'Mark as not revised' : 'Mark as revised'}
                    </button>
                    <Link className="btn ghost sm" to={`/subjects/${subject.id}`}>
                      Open syllabus
                    </Link>
                  </div>
                </div>
                <ContentBlocks blocks={blocks} subjectId={subject.id} />
                <p className="fine-print">
                  Generated study material for demonstration. A connected model will build this from your uploaded notes
                  and question papers.
                </p>
              </>
            ) : (
              <p className="muted">Select a sheet to read it here.</p>
            )}
          </div>
        </div>
      </section>

      <section className="revision-section">
        <SectionTitle eyebrow="Recent" title="Recently revised topics" />
        <div className="panel revived-panel">
          {recentlyRevised.length ? (
            recentlyRevised.map((item) => {
              const itemSubject = state.subjects.find((entry) => entry.id === item.subjectId);
              return (
                <div className="revived-row" key={item.id}>
                  <span>
                    <span className="revived-title">{item.title}</span>
                    <span className="muted-small">
                      {itemSubject?.name} · revised {formatDate(item.updatedAt)}
                    </span>
                  </span>
                  <button type="button" className="text-btn" onClick={() => setRevised(item.id, false)}>
                    Move back to revision
                  </button>
                </div>
              );
            })
          ) : (
            <p className="muted">Nothing marked revised yet. Open a sheet and mark it when it feels solid.</p>
          )}
        </div>
      </section>
    </div>
  );
}
