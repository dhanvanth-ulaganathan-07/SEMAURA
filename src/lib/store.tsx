import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import type { AppState, Profile, RevisionItem, Settings, Subject, TopicStatus, Unit } from './types';
import { freshState } from './data';
import { isoLocal, uid } from './utils';
import { api, payloadToSubject } from './api';

const STORAGE_KEY = 'semaura.state.v1';

interface StoreValue {
  state: AppState;
  syncError: string | null;
  dismissSyncError: () => void;
  upsertSubject: (subject: Subject) => void;
  addSubject: (subject: Subject) => void;
  removeSubject: (subjectId: string) => void;
  forgetSubject: (subjectId: string) => void;
  setTopicStatus: (subjectId: string, topicId: string, status: TopicStatus) => void;
  markStudied: (subjectId: string, topicId: string) => void;
  setRevised: (revisionId: string, revised: boolean) => void;
  recordQuiz: (subjectId: string, score: number, total: number) => void;
  logActivity: (minutes: number) => void;
  updateProfile: (patch: Partial<Profile>) => void;
  updateSettings: (patch: Partial<Settings>) => void;
  reset: (profileSeed?: Partial<Profile>) => void;
}

const StoreContext = createContext<StoreValue | null>(null);

function revisionFor(subject: Subject): RevisionItem[] {
  const templates: { type: RevisionItem['type']; title: string }[] = [
    { type: 'summary', title: 'Last-minute summary' },
    { type: 'formula', title: 'Formula and relations sheet' },
    { type: 'definitions', title: 'Definitions that score' },
    { type: 'keywords', title: 'Keyword map' },
  ];
  return templates.map((template) => ({
    id: uid('rev'),
    subjectId: subject.id,
    type: template.type,
    title: template.title,
    updatedAt: isoLocal(),
    revised: false,
  }));
}

function readState(): AppState {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return freshState();
    const parsed = JSON.parse(raw) as { version?: number; state?: AppState };
    if (parsed?.version === 1 && parsed.state?.subjects) {
      return {
        ...freshState(),
        ...parsed.state,
        // Only backend-backed (syllabus) subjects are real user subjects.
        subjects: (parsed.state.subjects ?? []).filter(
          (subject) => subject.source === 'syllabus'
        ),
        settings: { ...freshState().settings, ...parsed.state.settings },
        // Profile identity comes from the authenticated account, not cached state.
        profile: { ...freshState().profile },
      };
    }
  } catch {
    // Corrupt or blocked storage falls back to a fresh demonstration state.
  }
  return freshState();
}

export function StoreProvider({ children }: { children: React.ReactNode }) {
  const [state, setState] = useState<AppState>(readState);
  const [syncError, setSyncError] = useState<string | null>(null);
  const saveTimers = useRef(new Map<string, number>());
  const pendingUnits = useRef(new Map<string, Unit[]>());

  useEffect(() => {
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify({ version: 1, state }));
    } catch {
      // Storage may be unavailable; the session still works.
    }
  }, [state]);

  useEffect(() => {
    document.documentElement.classList.toggle('reduce-motion', state.settings.reduceMotion);
  }, [state.settings.reduceMotion]);

  useEffect(() => {
    const timers = saveTimers.current;
    return () => {
      timers.forEach((timer) => window.clearTimeout(timer));
    };
  }, []);

  const upsertSubject = useCallback((subject: Subject) => {
    setState((prev) => {
      const exists = prev.subjects.some((item) => item.id === subject.id);
      return {
        ...prev,
        subjects: exists
          ? prev.subjects.map((item) => (item.id === subject.id ? subject : item))
          : [...prev.subjects, subject],
        revision: exists ? prev.revision : [...revisionFor(subject), ...prev.revision],
      };
    });
  }, []);

  const addSubject = useCallback((subject: Subject) => {
    setState((prev) => ({
      ...prev,
      subjects: [...prev.subjects, subject],
      revision: [...revisionFor(subject), ...prev.revision],
    }));
  }, []);

  const removeSubject = useCallback((subjectId: string) => {
    const subject = state.subjects.find((item) => item.id === subjectId);
    setState((prev) => ({
      ...prev,
      subjects: prev.subjects.filter((item) => item.id !== subjectId),
      revision: prev.revision.filter((item) => item.subjectId !== subjectId),
      recent: prev.recent.filter((entry) => entry.subjectId !== subjectId),
      quiz: prev.quiz.filter((entry) => entry.subjectId !== subjectId),
    }));
    if (subject?.source === 'syllabus') {
      api.deleteSubject(subjectId).catch((error: unknown) => {
        setSyncError(error instanceof Error ? error.message : 'The subject could not be removed from the server.');
      });
    }
  }, [state.subjects]);

  const forgetSubject = useCallback((subjectId: string) => {
    setState((prev) => ({
      ...prev,
      subjects: prev.subjects.filter((item) => item.id !== subjectId),
      revision: prev.revision.filter((item) => item.subjectId !== subjectId),
      recent: prev.recent.filter((entry) => entry.subjectId !== subjectId),
      quiz: prev.quiz.filter((entry) => entry.subjectId !== subjectId),
    }));
  }, []);

  const logActivity = useCallback((minutes: number) => {
    setState((prev) => {
      const today = isoLocal();
      const exists = prev.activity.some((entry) => entry.date === today);
      const activity = exists
        ? prev.activity.map((entry) => (entry.date === today ? { ...entry, minutes: entry.minutes + minutes } : entry))
        : [...prev.activity, { date: today, minutes }].slice(-60);
      return { ...prev, activity };
    });
  }, []);

  const scheduleServerSave = useCallback((subjectId: string, units: Unit[]) => {
    pendingUnits.current.set(subjectId, units);
    const existing = saveTimers.current.get(subjectId);
    if (existing) window.clearTimeout(existing);
    const timer = window.setTimeout(() => {
      saveTimers.current.delete(subjectId);
      const latest = pendingUnits.current.get(subjectId);
      pendingUnits.current.delete(subjectId);
      if (!latest) return;
      api.saveSyllabus(subjectId, latest).catch((error: unknown) => {
        setSyncError(
          error instanceof Error ? error.message : 'The syllabus could not be saved to the server.'
        );
      });
    }, 800);
    saveTimers.current.set(subjectId, timer);
  }, []);

  const setTopicStatus = useCallback(
    (subjectId: string, topicId: string, status: TopicStatus) => {
      setState((prev) => {
        const subject = prev.subjects.find((item) => item.id === subjectId);
        if (!subject) return prev;
        const units = subject.units.map((unit) => ({
          ...unit,
          topics: unit.topics.map((topic) => (topic.id === topicId ? { ...topic, status } : topic)),
        }));
        if (subject.source === 'syllabus') scheduleServerSave(subjectId, units);
        return {
          ...prev,
          subjects: prev.subjects.map((item) => (item.id === subjectId ? { ...item, units } : item)),
        };
      });
    },
    [scheduleServerSave]
  );

  const markStudied = useCallback((subjectId: string, topicId: string) => {
    setState((prev) => {
      const entry = { subjectId, topicId, at: new Date().toISOString() };
      const recent = [entry, ...prev.recent.filter((item) => !(item.subjectId === subjectId && item.topicId === topicId))].slice(0, 8);
      const today = isoLocal();
      const exists = prev.activity.some((item) => item.date === today);
      const activity = exists
        ? prev.activity.map((item) => (item.date === today ? { ...item, minutes: item.minutes + 3 } : item))
        : [...prev.activity, { date: today, minutes: 3 }].slice(-60);
      return { ...prev, recent, activity };
    });
  }, []);

  const setRevised = useCallback((revisionId: string, revised: boolean) => {
    setState((prev) => ({
      ...prev,
      revision: prev.revision.map((item) => (item.id === revisionId ? { ...item, revised, updatedAt: isoLocal() } : item)),
    }));
  }, []);

  const recordQuiz = useCallback((subjectId: string, score: number, total: number) => {
    setState((prev) => ({
      ...prev,
      quiz: [...prev.quiz, { subjectId, score, total }],
      activity: prev.activity.map((item) => (item.date === isoLocal() ? { ...item, minutes: item.minutes + 4 } : item)),
    }));
  }, []);

  const updateProfile = useCallback((patch: Partial<Profile>) => {
    setState((prev) => ({ ...prev, profile: { ...prev.profile, ...patch } }));
  }, []);

  const updateSettings = useCallback((patch: Partial<Settings>) => {
    setState((prev) => ({ ...prev, settings: { ...prev.settings, ...patch } }));
  }, []);

  const refreshSubjects = useCallback(async () => {
    try {
      const payloads = await api.listSubjects();
      const mapped = payloads.map(payloadToSubject);
      setState((prev) => {
        const backendIds = new Set(mapped.map((subject) => subject.id));
        // Backend is the single source of truth: keep only subjects that still exist on the server.
        const kept = prev.subjects.filter((subject) => backendIds.has(subject.id));
        const byId = new Map(kept.map((subject) => [subject.id, subject]));
        mapped.forEach((subject) => byId.set(subject.id, subject));
        const knownRevision = new Set(prev.revision.map((item) => item.subjectId));
        const newRevision = mapped.filter((subject) => !knownRevision.has(subject.id)).flatMap(revisionFor);
        return {
          ...prev,
          subjects: [...byId.values()],
          revision: [...newRevision, ...prev.revision],
        };
      });
    } catch {
      // The backend may not be running yet; cached and demonstration data stay usable.
    }
  }, []);

  useEffect(() => {
    void refreshSubjects();
  }, [refreshSubjects]);

  const reset = useCallback((profileSeed?: Partial<Profile>) => {
    const next = freshState();
    if (profileSeed) {
      next.profile = { ...next.profile, ...profileSeed };
    }
    setState(next);
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify({ version: 1, state: next }));
    } catch {
      // Ignore storage failures.
    }
    void refreshSubjects();
  }, [refreshSubjects]);

  const value = useMemo<StoreValue>(
    () => ({
      state,
      syncError,
      dismissSyncError: () => setSyncError(null),
      upsertSubject,
      addSubject,
      removeSubject,
      forgetSubject,
      setTopicStatus,
      markStudied,
      setRevised,
      recordQuiz,
      logActivity,
      updateProfile,
      updateSettings,
      reset,
    }),
    [
      state,
      syncError,
      upsertSubject,
      addSubject,
      removeSubject,
      forgetSubject,
      setTopicStatus,
      markStudied,
      setRevised,
      recordQuiz,
      logActivity,
      updateProfile,
      updateSettings,
      reset,
    ]
  );

  return <StoreContext.Provider value={value}>{children}</StoreContext.Provider>;
}

export function useStore() {
  const context = useContext(StoreContext);
  if (!context) throw new Error('useStore must be used inside StoreProvider');
  return context;
}
