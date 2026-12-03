import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useStore } from '../lib/store';

function Toggle({ label, note, value, onChange }: { label: string; note: string; value: boolean; onChange: (value: boolean) => void }) {
  return (
    <div className="setting-row">
      <div>
        <p className="setting-label">{label}</p>
        <p className="muted-small">{note}</p>
      </div>
      <button
        type="button"
        role="switch"
        aria-checked={value}
        aria-label={label}
        className={`switch ${value ? 'on' : ''}`}
        onClick={() => onChange(!value)}
      >
        <span className="switch-knob" />
      </button>
    </div>
  );
}

export default function Settings() {
  const { state, updateProfile, updateSettings, reset } = useStore();
  const [confirming, setConfirming] = useState(false);
  const { profile, settings } = state;

  return (
    <div className="page">
      <header className="page-head">
        <p className="eyebrow">Preferences</p>
        <div className="head-row">
          <div>
            <h1 className="display">Settings</h1>
            <p className="page-sub">Your identity, reading preferences and the data stored in this browser.</p>
          </div>
          <Link className="btn ghost" to="/profile">
            View profile
          </Link>
        </div>
      </header>

      <div className="settings-grid">
        <section className="panel panel-pad">
          <p className="eyebrow">Student</p>
          <h2 className="panel-title">Your details</h2>
          <label className="field">
            <span className="label">Name</span>
            <input className="input" value={profile.name} onChange={(event) => updateProfile({ name: event.target.value })} />
          </label>
          <label className="field">
            <span className="label">Programme</span>
            <input
              className="input"
              value={profile.programme}
              onChange={(event) => updateProfile({ programme: event.target.value })}
            />
          </label>
          <label className="field">
            <span className="label">Current semester</span>
            <input
              className="input"
              value={profile.semester}
              onChange={(event) => updateProfile({ semester: event.target.value })}
            />
          </label>
          <p className="fine-print">Changes save to this browser immediately. No account is required.</p>
        </section>

        <section className="panel panel-pad">
          <p className="eyebrow">Reading</p>
          <h2 className="panel-title">Study preferences</h2>

          <label className="field">
            <span className="label">Reading width</span>
            <select
              className="input select"
              value={settings.readingWidth}
              onChange={(event) => updateSettings({ readingWidth: event.target.value as 'comfortable' | 'wide' })}
            >
              <option value="comfortable">Comfortable · narrower measure</option>
              <option value="wide">Wide · more text per line</option>
            </select>
          </label>

          <div className="setting-list">
            <Toggle
              label="Reduce motion"
              note="Removes page and hover transitions across the interface."
              value={settings.reduceMotion}
              onChange={(value) => updateSettings({ reduceMotion: value })}
            />
            <Toggle
              label="Exam reminders"
              note="Highlights exams that fall within seven days."
              value={settings.examReminders}
              onChange={(value) => updateSettings({ examReminders: value })}
            />
            <Toggle
              label="Auto-save revision notes"
              note="Keeps generated sheets available in the revision centre."
              value={settings.autoSaveNotes}
              onChange={(value) => updateSettings({ autoSaveNotes: value })}
            />
          </div>
        </section>

        <section className="panel panel-pad settings-span">
          <p className="eyebrow">Local data</p>
          <h2 className="panel-title">Local data</h2>
          <p className="page-sub">
            Subjects, topic status, revision flags, practice scores and study minutes are stored in this browser’s
            localStorage. Nothing leaves your computer.
          </p>

          {confirming ? (
            <div className="confirm-row">
              <p>This clears the subjects, progress marks and revision flags stored in this browser, then reloads from the server.</p>
              <div className="confirm-actions">
                <button type="button" className="btn ghost sm" onClick={() => setConfirming(false)}>
                  Cancel
                </button>
                <button
                  type="button"
                  className="btn primary sm"
                  onClick={() => {
                    reset();
                    setConfirming(false);
                  }}
                >
                  Reset everything
                </button>
              </div>
            </div>
          ) : (
            <button type="button" className="btn ghost" onClick={() => setConfirming(true)}>
              Reset local data
            </button>
          )}
        </section>
      </div>
    </div>
  );
}
