import { Navigate } from 'react-router-dom';
import { useEffect, useState } from 'react';
import { useAuth } from '../lib/auth';
import { api } from '../lib/api';

const BLOCK_REASONS = [
  'Suspected illegal activity',
  'Misuse of the platform',
  'Abusive behaviour',
  'Violation of platform policies',
  'Other',
];

interface Student {
  id: string;
  name: string;
  department: string;
  semester: string;
  status: string;
}

interface HistoryEvent {
  id: string;
  action: string;
  reason: string;
  note: string;
  disclosed: number;
  performed_by: string;
  performed_at: string;
}

export default function Admin() {
  const { user, loading } = useAuth();
  const [students, setStudents] = useState<Student[]>([]);
  const [total, setTotal] = useState(0);
  const [query, setQuery] = useState('');
  const [department, setDepartment] = useState('');
  const [semester, setSemester] = useState('');
  const [status, setStatus] = useState('');

  const [blockTarget, setBlockTarget] = useState<Student | null>(null);
  const [blockReason, setBlockReason] = useState(BLOCK_REASONS[0]);
  const [blockNote, setBlockNote] = useState('');
  const [blockDisclose, setBlockDisclose] = useState(false);
  const [blockSubmitting, setBlockSubmitting] = useState(false);

  const [unblockTarget, setUnblockTarget] = useState<Student | null>(null);
  const [unblockSubmitting, setUnblockSubmitting] = useState(false);

  const [historyTarget, setHistoryTarget] = useState<Student | null>(null);
  const [historyEvents, setHistoryEvents] = useState<HistoryEvent[]>([]);
  const [historyLoading, setHistoryLoading] = useState(false);

  const [message, setMessage] = useState('');

  async function load() {
    const data = await api.adminListStudents({
      query,
      department,
      semester,
      status,
    });
    setStudents(data?.students ?? []);
    setTotal(data?.total ?? 0);
  }

  useEffect(() => {
    if (user?.role === 'admin') void load();
  }, [user]);

  async function submitBlock() {
    if (!blockTarget) return;
    setBlockSubmitting(true);
    try {
      await api.adminBlockStudent(blockTarget.id, {
        reason: blockReason,
        note: blockNote,
        discloseReason: blockDisclose,
      });
      setBlockTarget(null);
      setBlockNote('');
      setBlockReason(BLOCK_REASONS[0]);
      setBlockDisclose(false);
      setMessage(`Blocked ${blockTarget.name}.`);
      await load();
    } catch (err: any) {
      setMessage(err?.message || 'Could not block account.');
    } finally {
      setBlockSubmitting(false);
    }
  }

  async function submitUnblock() {
    if (!unblockTarget) return;
    setUnblockSubmitting(true);
    try {
      await api.adminUnblockStudent(unblockTarget.id);
      setUnblockTarget(null);
      setMessage(`Unblocked ${unblockTarget.name}.`);
      await load();
    } catch (err: any) {
      setMessage(err?.message || 'Could not unblock account.');
    } finally {
      setUnblockSubmitting(false);
    }
  }

  async function openHistory(student: Student) {
    setHistoryTarget(student);
    setHistoryLoading(true);
    try {
      const events = await api.adminAccountHistory(student.id);
      setHistoryEvents(events);
    } catch (err: any) {
      setHistoryEvents([]);
      setMessage(err?.message || 'Could not load account history.');
    } finally {
      setHistoryLoading(false);
    }
  }

  const displayValue = (value: unknown) => {
    const text = String(value ?? '').trim();
    return text ? text : 'Not provided';
  };

  if (loading) return null;
  if (!user || user.role !== 'admin') return <Navigate to="/login" replace />;

  return (
    <div className="page">
      <header className="page-head">
        <p className="eyebrow">Administration</p>
        <h1 className="display">Admin Panel</h1>
        <p className="page-sub">
          Student accounts and their public profile details. Academic records are
          not exposed here.
        </p>
      </header>

      <section className="panel panel-pad">
        <div className="head-row">
          <div>
            <p className="label">Total students</p>
            <p className="stat-value">{String(total).padStart(2, '0')}</p>
          </div>
        </div>

        {message && (
          <p className="muted" style={{ marginTop: 12 }}>
            {message}
          </p>
        )}

        <div className="field-row" style={{ marginTop: 24 }}>
          <div className="field">
            <label className="label" htmlFor="admin-query">Search name</label>
            <input
              id="admin-query"
              className="input"
              placeholder="Search name"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </div>
          <div className="field">
            <label className="label" htmlFor="admin-department">Department</label>
            <input
              id="admin-department"
              className="input"
              placeholder="Department"
              value={department}
              onChange={(e) => setDepartment(e.target.value)}
            />
          </div>
          <div className="field">
            <label className="label" htmlFor="admin-semester">Semester</label>
            <input
              id="admin-semester"
              className="input"
              placeholder="Semester"
              value={semester}
              onChange={(e) => setSemester(e.target.value)}
            />
          </div>
          <div className="field">
            <label className="label" htmlFor="admin-status">Status</label>
            <select
              id="admin-status"
              className="input"
              value={status}
              onChange={(e) => setStatus(e.target.value)}
            >
              <option value="">All</option>
              <option value="active">Active</option>
              <option value="blocked">Blocked</option>
            </select>
          </div>
        </div>

        <div style={{ marginTop: 18 }}>
          <button type="button" className="btn primary" onClick={() => void load()}>
            Filter
          </button>
        </div>

        <div className="table-wrap" style={{ marginTop: 24 }}>
          <table>
            <thead>
              <tr>
                <th>Name</th>
                <th>Department</th>
                <th>Semester</th>
                <th>Status</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {students.length === 0 ? (
                <tr>
                  <td colSpan={5} className="muted">
                    No students match the current filters.
                  </td>
                </tr>
              ) : (
                students.map((student) => (
                  <tr key={student.id}>
                    <td>{displayValue(student.name)}</td>
                    <td>{displayValue(student.department)}</td>
                    <td>{displayValue(student.semester)}</td>
                    <td>
                      <span
                        className={student.status === 'blocked' ? 'badge danger' : 'badge'}
                      >
                        {student.status === 'blocked' ? 'Blocked' : 'Active'}
                      </span>
                    </td>
                    <td>
                      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                        {student.status === 'blocked' ? (
                          <button
                            type="button"
                            className="btn"
                            onClick={() => setUnblockTarget(student)}
                          >
                            Unblock
                          </button>
                        ) : (
                          <button
                            type="button"
                            className="btn"
                            onClick={() => setBlockTarget(student)}
                          >
                            Block
                          </button>
                        )}
                        <button
                          type="button"
                          className="btn secondary"
                          onClick={() => void openHistory(student)}
                        >
                          History
                        </button>
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>

      {blockTarget && (
        <div className="modal-backdrop" role="dialog" aria-modal="true">
          <div className="modal panel panel-pad">
            <h2 className="display">Block account</h2>
            <p className="muted">
              Block {blockTarget.name}? This will immediately revoke access.
            </p>
            <div className="field" style={{ marginTop: 16 }}>
              <label className="label" htmlFor="block-reason">Reason</label>
              <select
                id="block-reason"
                className="input"
                value={blockReason}
                onChange={(e) => setBlockReason(e.target.value)}
              >
                {BLOCK_REASONS.map((reason) => (
                  <option key={reason} value={reason}>
                    {reason}
                  </option>
                ))}
              </select>
            </div>
            <div className="field" style={{ marginTop: 16 }}>
              <label className="label" htmlFor="block-note">Optional explanation</label>
              <textarea
                id="block-note"
                className="input"
                rows={3}
                value={blockNote}
                onChange={(e) => setBlockNote(e.target.value)}
              />
            </div>
            <div style={{ marginTop: 16 }}>
              <label>
                <input
                  type="checkbox"
                  checked={blockDisclose}
                  onChange={(e) => setBlockDisclose(e.target.checked)}
                />{' '}
                Disclose reason to student
              </label>
            </div>
            <div style={{ marginTop: 20, display: 'flex', gap: 12 }}>
              <button
                type="button"
                className="btn danger"
                disabled={blockSubmitting}
                onClick={() => void submitBlock()}
              >
                {blockSubmitting ? 'Blocking...' : 'Confirm block'}
              </button>
              <button
                type="button"
                className="btn"
                onClick={() => setBlockTarget(null)}
              >
                Cancel
              </button>
            </div>
          </div>
        </div>
      )}

      {unblockTarget && (
        <div className="modal-backdrop" role="dialog" aria-modal="true">
          <div className="modal panel panel-pad">
            <h2 className="display">Unblock account</h2>
            <p className="muted">
              Restore access for {unblockTarget.name}? Their password and records
              remain unchanged.
            </p>
            <div style={{ marginTop: 20, display: 'flex', gap: 12 }}>
              <button
                type="button"
                className="btn primary"
                disabled={unblockSubmitting}
                onClick={() => void submitUnblock()}
              >
                {unblockSubmitting ? 'Unblocking...' : 'Confirm unblock'}
              </button>
              <button
                type="button"
                className="btn"
                onClick={() => setUnblockTarget(null)}
              >
                Cancel
              </button>
            </div>
          </div>
        </div>
      )}

      {historyTarget && (
        <div className="modal-backdrop" role="dialog" aria-modal="true">
          <div className="modal panel panel-pad">
            <h2 className="display">Account history</h2>
            <p className="muted">{historyTarget.name}</p>
            {historyLoading ? (
              <p className="muted">Loading...</p>
            ) : historyEvents.length === 0 ? (
              <p className="muted">No account status changes recorded.</p>
            ) : (
              <div className="table-wrap" style={{ marginTop: 16 }}>
                <table>
                  <thead>
                    <tr>
                      <th>Action</th>
                      <th>Reason</th>
                      <th>When</th>
                    </tr>
                  </thead>
                  <tbody>
                    {historyEvents.map((event) => (
                      <tr key={event.id}>
                        <td>{event.action}</td>
                        <td>{event.reason || '—'}</td>
                        <td>{event.performed_at}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <div style={{ marginTop: 20 }}>
              <button
                type="button"
                className="btn"
                onClick={() => setHistoryTarget(null)}
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}