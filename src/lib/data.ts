import type { AppState, Profile, Settings } from './types';

const DEFAULT_PROFILE: Profile = {
  name: '',
  programme: '',
  semester: '',
};

const DEFAULT_SETTINGS: Settings = {
  readingWidth: 'comfortable',
  reduceMotion: false,
  examReminders: true,
  autoSaveNotes: true,
};

export function freshState(): AppState {
  return {
    subjects: [],
    revision: [],
    activity: [],
    quiz: [],
    recent: [],
    profile: { ...DEFAULT_PROFILE },
    settings: { ...DEFAULT_SETTINGS },
  };
}
