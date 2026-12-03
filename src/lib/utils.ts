import type { Subject, Topic } from './types';

export const ROMAN = ['I', 'II', 'III', 'IV', 'V', 'VI', 'VII', 'VIII'];

export function pad(n: number) {
  return String(n).padStart(2, '0');
}

export function isoLocal(date = new Date()) {
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

export function daysUntil(iso?: string): number | null {
  if (!iso) return null;
  const target = new Date(`${iso}T00:00:00`);
  if (Number.isNaN(target.getTime())) return null;
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  return Math.round((target.getTime() - today.getTime()) / 86400000);
}

export function formatDate(iso?: string) {
  if (!iso) return 'Not scheduled';
  const date = new Date(`${iso}T00:00:00`);
  if (Number.isNaN(date.getTime())) return 'Not scheduled';
  return date.toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' });
}

export function longDate(date = new Date()) {
  return date.toLocaleDateString('en-GB', {
    weekday: 'long',
    day: 'numeric',
    month: 'long',
  });
}

export function greeting() {
  const hour = new Date().getHours();
  if (hour < 5) return 'Good night.';
  if (hour < 12) return 'Good morning.';
  if (hour < 17) return 'Good afternoon.';
  return 'Good evening.';
}

export function examCountdown(iso?: string) {
  const days = daysUntil(iso);
  if (days === null) return { label: 'No date set', days };
  if (days < 0) return { label: 'Completed', days };
  if (days === 0) return { label: 'Today', days };
  if (days === 1) return { label: 'Tomorrow', days };
  return { label: `${days} days left`, days };
}

export function plural(n: number, word: string, many = `${word}s`) {
  return `${n} ${n === 1 ? word : many}`;
}

export function minutesText(total: number) {
  if (total <= 0) return 'No time logged';
  const hours = Math.floor(total / 60);
  const minutes = total % 60;
  if (!hours) return `${minutes} min`;
  if (!minutes) return `${hours} h`;
  return `${hours} h ${minutes} min`;
}

export function topicStatusWeight(status: Topic['status']) {
  return status === 'completed' ? 1 : status === 'learning' ? 0.5 : 0;
}

export function subjectProgress(subject: Subject) {
  const topics = subject.units.flatMap((unit) => unit.topics);
  if (!topics.length) return 0;
  const weight = topics.reduce((sum, topic) => sum + topicStatusWeight(topic.status), 0);
  return Math.round((weight / topics.length) * 100);
}

export function subjectCounts(subject: Subject) {
  const topics = subject.units.flatMap((unit) => unit.topics);
  return {
    topics: topics.length,
    completed: topics.filter((t) => t.status === 'completed').length,
    learning: topics.filter((t) => t.status === 'learning').length,
    remaining: topics.filter((t) => t.status !== 'completed').length,
    units: subject.units.length,
    unitsComplete: subject.units.filter((u) => u.topics.every((t) => t.status === 'completed')).length,
  };
}

export function allTopics(subject: Subject) {
  return subject.units.flatMap((unit) => unit.topics.map((topic) => ({ unit, topic })));
}

export function nextTopic(subject: Subject) {
  const flat = allTopics(subject);
  return flat.find((entry) => entry.topic.status === 'learning') ?? flat.find((entry) => entry.topic.status === 'not-started') ?? flat[0];
}

export function overallProgress(subjects: Subject[]) {
  const topics = subjects.flatMap((s) => s.units.flatMap((u) => u.topics));
  if (!topics.length) return 0;
  const weight = topics.reduce((sum, topic) => sum + topicStatusWeight(topic.status), 0);
  return Math.round((weight / topics.length) * 100);
}

export function sortSubjectsByExam(subjects: Subject[]) {
  return [...subjects].sort((a, b) => {
    const da = daysUntil(a.examDate);
    const db = daysUntil(b.examDate);
    if (da === null && db === null) return a.name.localeCompare(b.name);
    if (da === null) return 1;
    if (db === null) return -1;
    return da - db;
  });
}

export function initials(name: string) {
  return name
    .split(' ')
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() ?? '')
    .join('');
}

export function uid(prefix: string) {
  return `${prefix}-${Math.random().toString(36).slice(2, 9)}`;
}
