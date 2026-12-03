import React from 'react';
import type { TopicStatus } from '../lib/types';

export function Bar({ value, tone = 'violet' }: { value: number; tone?: 'violet' | 'blue' | 'ok' | 'warm' }) {
  const clamped = Math.max(0, Math.min(100, Math.round(value)));
  return (
    <div className="bar" role="progressbar" aria-valuenow={clamped} aria-valuemin={0} aria-valuemax={100}>
      <span className={`bar-fill ${tone}`} style={{ width: `${clamped}%` }} />
    </div>
  );
}

export function StatusDot({ status }: { status: TopicStatus }) {
  return <span className={`dot ${status}`} aria-hidden="true" />;
}

export function StatusPicker({
  value,
  onChange,
  compact = false,
}: {
  value: TopicStatus;
  onChange: (status: TopicStatus) => void;
  compact?: boolean;
}) {
  const options: { id: TopicStatus; label: string }[] = [
    { id: 'not-started', label: 'Not started' },
    { id: 'learning', label: 'Learning' },
    { id: 'completed', label: 'Completed' },
  ];
  return (
    <div className={`status-picker ${compact ? 'compact' : ''}`} role="group" aria-label="Topic status">
      {options.map((option) => (
        <button
          key={option.id}
          type="button"
          className={`status-option ${option.id} ${value === option.id ? 'on' : ''}`}
          onClick={(event) => {
            event.stopPropagation();
            onChange(option.id);
          }}
          aria-pressed={value === option.id}
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}

export function SectionTitle({
  eyebrow,
  title,
  aside,
}: {
  eyebrow?: string;
  title: string;
  aside?: React.ReactNode;
}) {
  return (
    <div className="section-title">
      <div>
        {eyebrow && <p className="eyebrow">{eyebrow}</p>}
        <h2>{title}</h2>
      </div>
      {aside}
    </div>
  );
}

export function EmptyNote({ children }: { children: React.ReactNode }) {
  return <p className="empty-note">{children}</p>;
}
