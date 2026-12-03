import type {
  ChatSessionInfo,
  ChatTranscript,
  Discipline,
  ExamIntensity,
  ExamPlan,
  ExamPlanListItem,
  ExamTaskStatus,
  GeneratedQuestions,
  ProgressOverview,
  PracticeResults,
  PracticeSession,
  PracticeSet,
  PracticeSetConfig,
  PyqAnalysis,
  PyqEvidence,
  PyqGroup,
  PyqPaper,
  PyqQuestion,
  PyqReviewState,
  QuestionBankEntry,
  QuestionDifficulty,
  QuestionReviewStatus,
  QuestionSource,
  QuestionType,
  SavedAnswerInfo,
  SavedAnswerInput,
  StudyActivityKind,
  StudyActivityResult,
  StudyAnswer,
  StudyMaterial,
  Subject,
  SubjectCounts,
  SubjectDeletion,
  SubjectProgress,
  TopicProgress,
  TopicProgressStatus,
  TopicStatus,
  Unit,
  WeakTopics,
} from './types';

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/+$/, '');

export const MAX_UPLOAD_MB = 25;
export const MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024;

export const MAX_MATERIAL_MB = 25;
export const MAX_MATERIAL_BYTES = MAX_MATERIAL_MB * 1024 * 1024;
export const MATERIAL_ACCEPT = '.pdf,.docx,.txt';

export const MAX_PYQ_MB = 25;
export const MAX_PYQ_BYTES = MAX_PYQ_MB * 1024 * 1024;
export const PYQ_ACCEPT = '.pdf';

const OFFLINE_MESSAGE =
  'The syllabus service is not running. Start the backend on 127.0.0.1:5000 (see the setup notes) and try again.';

export class ApiError extends Error {
  code: string;
  status: number;
  retryable: boolean;
  details: Record<string, unknown>;

  constructor(
    code: string,
    message: string,
    status = 0,
    retryable = false,
    details: Record<string, unknown> = {}
  ) {
    super(message);
    this.name = 'ApiError';
    this.code = code;
    this.status = status;
    this.retryable = retryable;
    this.details = details;
  }
}

export interface ApiSubtopic {
  id: string;
  name: string;
}

export interface ApiTopic {
  id: string;
  name: string;
  status: TopicStatus;
  needsReview: boolean;
  subtopics: ApiSubtopic[];
}

export interface ApiUnit {
  id: string;
  unitNumber: number;
  unitTitle: string;
  needsVerification: boolean;
  topics: ApiTopic[];
}

export interface ApiDocument {
  id: string;
  subjectId: string;
  filename: string;
  size: number;
  pageCount: number | null;
  status: 'processing' | 'ready' | 'failed';
  stage: number;
  stageLabel: string;
  message: string;
  needsOcr: boolean;
  ocrUsed: boolean;
  parser: 'llm' | 'heuristic' | null;
  requiresVerification: boolean;
  warnings: string[];
  error: { code: string; message: string } | null;
  textChars: number;
  createdAt: string;
  updatedAt: string;
}

export interface ApiSubjectPayload {
  subject: {
    id: string;
    name: string;
    code: string;
    semester: string;
    examDate: string | null;
    discipline: Discipline;
    source: 'syllabus';
    documentId: string | null;
    createdAt: string;
    updatedAt: string;
  };
  document: ApiDocument | null;
  units: ApiUnit[];
  objectives: string[];
  outcomes: string[];
  referenceBooks: string[];
  notes: string[];
  requiresVerification: boolean;
}

export interface ApiStatus {
  documentId: string;
  subjectId: string;
  status: 'processing' | 'ready' | 'failed';
  stage: number;
  stageLabel: string;
  message: string;
  needsOcr: boolean;
  ocrUsed: boolean;
  parser: 'llm' | 'heuristic' | null;
  requiresVerification: boolean;
  warnings: string[];
  error: { code: string; message: string } | null;
  done: boolean;
  retryable: boolean;
}

export interface UploadHandlers {
  onProgress?: (percent: number) => void;
}

export interface MaterialPreviewWindow {
  id: string;
  text: string;
  offset: number;
  nextOffset: number;
  hasMore: boolean;
  totalChars: number;
}

export interface PyqQuestionFilters {
  subjectId?: string;
  paperId?: string;
  year?: number;
  marks?: number | 'missing';
  unitId?: string;
  topicId?: string;
  query?: string;
  review?: 'needs' | 'unmapped';
}

export interface CreateSubjectInput {
  file: File;
  name: string;
  code: string;
  semester: string;
  examDate: string;
}

export interface QuestionFilters {
  subjectId?: string;
  unitId?: string;
  topicId?: string;
  marks?: number;
  difficulty?: QuestionDifficulty;
  source?: QuestionSource;
  review?: QuestionReviewStatus;
  query?: string;
}

export interface GenerateQuestionsInput {
  subjectId: string;
  unitId?: string;
  topicId?: string;
  marks: number;
  difficulty: QuestionDifficulty;
  count: number;
  questionType: QuestionType;
  includeMaterial: boolean;
  includePyq: boolean;
  save?: boolean;
}

export interface CreateQuestionInput {
  subjectId: string;
  unitId?: string | null;
  topicId?: string | null;
  text: string;
  marks: number | null;
  difficulty: QuestionDifficulty;
  questionType: QuestionType;
  source: 'manual' | 'ai_generated';
  explanation?: string;
  answerReference?: string;
  options?: string[];
  correctOption?: string;
}

export interface CreatePracticeSetInput {
  subjectId: string;
  title?: string;
  questionIds: string[];
  pyqQuestionIds?: string[];
  config: PracticeSetConfig;
}

function apiErrorFrom(status: number, body: unknown): ApiError {
  const payload = (
    body as
      | {
          error?: {
            code?: string;
            message?: string;
            retryable?: boolean;
            details?: Record<string, unknown>;
          };
        }
      | null
  )?.error;
  return new ApiError(
    payload?.code ?? 'request_failed',
    payload?.message ?? `The syllabus service answered with HTTP ${status}.`,
    status,
    payload?.retryable ?? status >= 500,
    payload?.details ?? {}
  );
}

const CLIENT_KEY = 'semaura.client.v1';
let cachedClientId = '';

export function getClientId(): string {
  if (cachedClientId) return cachedClientId;
  try {
    const existing = window.localStorage.getItem(CLIENT_KEY);
    if (existing) {
      cachedClientId = existing;
      return existing;
    }
    const created =
      typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
        ? crypto.randomUUID()
        : `client-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
    window.localStorage.setItem(CLIENT_KEY, created);
    cachedClientId = created;
    return created;
  } catch {
    if (!cachedClientId) {
      cachedClientId = `client-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
    }
    return cachedClientId;
  }
}

function clientHeaders(headers?: HeadersInit): HeadersInit {
  return {
    ...((headers as Record<string, string> | undefined) ?? {}),
    'X-SEMAURA-CLIENT': getClientId(),
  };
}

function postJson(body: unknown): RequestInit {
  return {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  };
}

async function jsonRequest<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, { ...init, credentials: 'include', headers: clientHeaders(init?.headers) });
  } catch {
    throw new ApiError('backend_unavailable', OFFLINE_MESSAGE, 0, true);
  }
  let body: unknown = null;
  try {
    body = await response.json();
  } catch {
    body = null;
  }
  if (!response.ok) {
    const apiError = apiErrorFrom(response.status, body);
    // Only global auth invalidation for the session check endpoint and for
    // blocked accounts. A stray 401 from other endpoints (e.g. /api/subjects
    // during load-balancing or before login) must not wipe the signed-in user
    // or trigger an invalidation loop.
    const shouldInvalidate =
      (response.status === 401 && path === '/api/auth/me') ||
      apiError.code === 'account_blocked';
    if (shouldInvalidate) {
      window.dispatchEvent(
        new CustomEvent('semaura:auth-invalidated', { detail: { code: apiError.code } })
      );
    }
    throw apiError;
  }
  return body as T;
}

function uploadRequest<T>(path: string, form: FormData, handlers?: UploadHandlers): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    let settled = false;

    const settle = (action: () => void) => {
      if (settled) return;
      settled = true;
      action();
    };

    xhr.open('POST', `${API_BASE_URL}${path}`);
    xhr.withCredentials = true;
    xhr.setRequestHeader('X-SEMAURA-CLIENT', getClientId());
    xhr.responseType = 'text';
    xhr.timeout = 120_000;

    xhr.upload.onprogress = (event) => {
      if (!event.lengthComputable || !handlers?.onProgress) return;
      handlers.onProgress(Math.min(100, Math.round((event.loaded / event.total) * 100)));
    };

    xhr.onload = () => {
      let body: unknown = null;
      try {
        body = JSON.parse(xhr.responseText);
      } catch {
        body = null;
      }
      if (xhr.status >= 200 && xhr.status < 300) {
        settle(() => resolve(body as T));
      } else {
        settle(() => reject(apiErrorFrom(xhr.status, body)));
      }
    };

    xhr.onerror = () =>
      settle(() => reject(new ApiError('backend_unavailable', OFFLINE_MESSAGE, 0, true)));
    xhr.ontimeout = () =>
      settle(() =>
        reject(
          new ApiError(
            'upload_timeout',
            'The upload did not finish in time. Check your connection and retry.',
            0,
            true
          )
        )
      );
    xhr.onabort = () =>
      settle(() => reject(new ApiError('upload_cancelled', 'The upload was cancelled.', 0, false)));

    xhr.send(form);
  });
}

export function toUnitsPayload(units: Unit[]) {
  return units.map((unit, index) => ({
    id: unit.id,
    unitNumber: unit.number ?? index + 1,
    title: unit.title,
    topics: unit.topics.map((topic) => ({
      id: topic.id,
      name: topic.title,
      status: topic.status,
      subtopics: topic.subtopics,
    })),
  }));
}

export function payloadToSubject(payload: ApiSubjectPayload): Subject {
  const document = payload.document;
  return {
    id: payload.subject.id,
    name: payload.subject.name,
    code: payload.subject.code || 'SEM 000',
    semester: payload.subject.semester || 'Semester',
    examDate: payload.subject.examDate ?? undefined,
    discipline: payload.subject.discipline,
    createdAt: payload.subject.createdAt,
    source: 'syllabus',
    units: payload.units.map((unit) => ({
      id: unit.id,
      number: unit.unitNumber,
      title: unit.unitTitle,
      needsReview: unit.needsVerification,
      topics: unit.topics.map((topic) => ({
        id: topic.id,
        title: topic.name,
        subtopics: topic.subtopics.map((subtopic) => subtopic.name),
        status: topic.status,
        needsReview: topic.needsReview,
      })),
    })),
    syllabus: document
      ? {
          documentId: document.id,
          filename: document.filename,
          pageCount: document.pageCount,
          parser: document.parser,
          needsOcr: document.needsOcr,
          ocrUsed: document.ocrUsed,
          warnings: document.warnings ?? [],
          requiresVerification: payload.requiresVerification,
          objectives: payload.objectives ?? [],
          outcomes: payload.outcomes ?? [],
          referenceBooks: payload.referenceBooks ?? [],
        }
      : undefined,
  };
}

export const api = {
  getMe: () => jsonRequest<{ user: any }>('/api/auth/me'),
  login: (identifier: string, password: string) =>
    jsonRequest<{ user: any }>('/api/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ identifier, password }),
    }),
  register: (data: any) =>
    jsonRequest<{ user: any }>('/api/auth/register', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    }),
  logout: () => jsonRequest<{ ok: boolean }>('/api/auth/logout', { method: 'POST' }),

  listSubjects: async (): Promise<ApiSubjectPayload[]> => {
    const data = await jsonRequest<{ subjects: ApiSubjectPayload[] }>('/api/subjects');
    return data.subjects ?? [];
  },

  getSyllabus: (subjectId: string) =>
    jsonRequest<ApiSubjectPayload>(`/api/syllabus/${encodeURIComponent(subjectId)}`),

  getStatus: (documentId: string) =>
    jsonRequest<ApiStatus>(`/api/syllabus/status/${encodeURIComponent(documentId)}`),

  createSubject: (input: CreateSubjectInput, handlers?: UploadHandlers) => {
    const form = new FormData();
    form.append('syllabus', input.file);
    if (input.name.trim()) form.append('name', input.name.trim());
    if (input.code.trim()) form.append('code', input.code.trim());
    if (input.semester.trim()) form.append('semester', input.semester.trim());
    if (input.examDate) form.append('examDate', input.examDate);
    return uploadRequest<ApiSubjectPayload>('/api/subjects', form, handlers);
  },

  uploadSyllabus: (subjectId: string, file: File, handlers?: UploadHandlers) => {
    const form = new FormData();
    form.append('subject_id', subjectId);
    form.append('syllabus', file);
    form.append('replace', 'true');
    return uploadRequest<ApiSubjectPayload>('/api/syllabus/upload', form, handlers);
  },

  saveSyllabus: (subjectId: string, units: Unit[]) =>
    jsonRequest<ApiSubjectPayload>(`/api/syllabus/${encodeURIComponent(subjectId)}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ units: toUnitsPayload(units) }),
    }),

  deleteSubject: (subjectId: string) =>
    jsonRequest<SubjectDeletion>(`/api/subjects/${encodeURIComponent(subjectId)}`, {
      method: 'DELETE',
    }),

  subjectCounts: (subjectId: string) =>
    jsonRequest<SubjectCounts>(
      `/api/subjects/${encodeURIComponent(subjectId)}/counts`
    ),

  listQuestions: async (filters: QuestionFilters = {}) => {
    const params = new URLSearchParams();
    if (filters.subjectId) params.set('subjectId', filters.subjectId);
    if (filters.unitId) params.set('unitId', filters.unitId);
    if (filters.topicId) params.set('topicId', filters.topicId);
    if (filters.marks !== undefined) params.set('marks', String(filters.marks));
    if (filters.difficulty) params.set('difficulty', filters.difficulty);
    if (filters.source) params.set('source', filters.source);
    if (filters.review) params.set('review', filters.review);
    const query = filters.query?.trim();
    if (query) params.set('query', query);
    const data = await jsonRequest<{ questions: QuestionBankEntry[] }>(
      `/api/questions?${params.toString()}`
    );
    return data.questions ?? [];
  },

  questionsPyqEvidence: (filters: { subjectId: string; unitId?: string; topicId?: string }) => {
    const params = new URLSearchParams({ subjectId: filters.subjectId });
    if (filters.unitId) params.set('unitId', filters.unitId);
    if (filters.topicId) params.set('topicId', filters.topicId);
    return jsonRequest<PyqEvidence>(`/api/questions/pyq-evidence?${params.toString()}`);
  },

  generateQuestions: (input: GenerateQuestionsInput) =>
    jsonRequest<GeneratedQuestions>('/api/questions/generate', postJson(input)),

  createQuestion: (input: CreateQuestionInput) =>
    jsonRequest<QuestionBankEntry>('/api/questions', postJson(input)),

  getQuestion: (questionId: string) =>
    jsonRequest<QuestionBankEntry>(`/api/questions/${encodeURIComponent(questionId)}`),

  updateQuestion: (
    questionId: string,
    patch: {
      text?: string;
      marks?: number | null;
      difficulty?: QuestionDifficulty;
      questionType?: QuestionType;
      unitId?: string | null;
      topicId?: string | null;
      explanation?: string;
      options?: string[];
      correctOption?: string;
      reviewStatus?: QuestionReviewStatus;
    }
  ) =>
    jsonRequest<QuestionBankEntry>(`/api/questions/${encodeURIComponent(questionId)}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(patch),
    }),

  deleteQuestion: (questionId: string) =>
    jsonRequest<{ ok: boolean; id: string; subjectId: string; pyqPreserved: boolean }>(
      `/api/questions/${encodeURIComponent(questionId)}`,
      { method: 'DELETE' }
    ),

  listPracticeSets: async (subjectId: string) => {
    const data = await jsonRequest<{ sets: PracticeSet[] }>(
      `/api/practice-sets?subjectId=${encodeURIComponent(subjectId)}`
    );
    return data.sets ?? [];
  },

  createPracticeSet: (input: CreatePracticeSetInput) =>
    jsonRequest<PracticeSet>('/api/practice-sets', postJson(input)),

  getPracticeSet: (setId: string) =>
    jsonRequest<PracticeSet>(`/api/practice-sets/${encodeURIComponent(setId)}`),

  updatePracticeSet: (
    setId: string,
    patch: { title?: string; questionIds?: string[]; config?: PracticeSetConfig }
  ) =>
    jsonRequest<PracticeSet>(`/api/practice-sets/${encodeURIComponent(setId)}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(patch),
    }),

  deletePracticeSet: (setId: string) =>
    jsonRequest<{ ok: boolean; id: string; subjectId: string; message: string }>(
      `/api/practice-sets/${encodeURIComponent(setId)}`,
      { method: 'DELETE' }
    ),

  startPracticeSession: (setId: string) =>
    jsonRequest<PracticeSession>('/api/practice-sessions', postJson({ setId })),

  listPracticeSessions: async (subjectId: string, status?: string) => {
    const params = new URLSearchParams({ subjectId });
    if (status) params.set('status', status);
    const data = await jsonRequest<{ sessions: PracticeSession['session'][] }>(
      `/api/practice-sessions?${params.toString()}`
    );
    return data.sessions ?? [];
  },

  getPracticeSession: (sessionId: string) =>
    jsonRequest<PracticeSession>(
      `/api/practice-sessions/${encodeURIComponent(sessionId)}`
    ),

  savePracticeAnswer: (
    sessionId: string,
    input: {
      itemId: string;
      answer?: string;
      selectedOption?: string;
      markedForReview?: boolean;
    }
  ) =>
    jsonRequest<PracticeSession>(
      `/api/practice-sessions/${encodeURIComponent(sessionId)}/answers`,
      postJson(input)
    ),

  submitPracticeSession: (sessionId: string) =>
    jsonRequest<PracticeResults>(
      `/api/practice-sessions/${encodeURIComponent(sessionId)}/submit`,
      { method: 'POST' }
    ),

  practiceResults: (sessionId: string) =>
    jsonRequest<PracticeResults>(
      `/api/practice-sessions/${encodeURIComponent(sessionId)}/results`
    ),

  deleteDocument: (documentId: string) =>
    jsonRequest<{ ok: boolean }>(`/api/syllabus/document/${encodeURIComponent(documentId)}`, {
      method: 'DELETE',
    }),

  listMaterials: async (
    filters: { subjectId?: string; fileType?: string; query?: string } = {}
  ) => {
    const params = new URLSearchParams();
    if (filters.subjectId) params.set('subjectId', filters.subjectId);
    if (filters.fileType) params.set('fileType', filters.fileType);
    const query = filters.query?.trim();
    if (query) params.set('query', query);
    const suffix = params.toString();
    const data = await jsonRequest<{ materials: StudyMaterial[] }>(
      `/api/materials${suffix ? `?${suffix}` : ''}`
    );
    return data.materials ?? [];
  },

  uploadMaterial: (
    input: { file: File; subjectId: string; unitId?: string },
    handlers?: UploadHandlers
  ) => {
    const form = new FormData();
    form.append('file', input.file);
    form.append('subject_id', input.subjectId);
    if (input.unitId) form.append('unit_id', input.unitId);
    return uploadRequest<StudyMaterial>('/api/materials', form, handlers);
  },

  getMaterial: (materialId: string) =>
    jsonRequest<StudyMaterial>(`/api/materials/${encodeURIComponent(materialId)}`),

  getMaterialPreview: (materialId: string, offset: number, limit = 12_000) =>
    jsonRequest<MaterialPreviewWindow>(
      `/api/materials/${encodeURIComponent(materialId)}/preview?offset=${offset}&limit=${limit}`
    ),

  updateMaterial: (
    materialId: string,
    patch: { name?: string; unitId?: string | null }
  ) =>
    jsonRequest<StudyMaterial>(`/api/materials/${encodeURIComponent(materialId)}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(patch),
    }),

  deleteMaterial: (materialId: string) =>
    jsonRequest<{ ok: boolean; id: string }>(
      `/api/materials/${encodeURIComponent(materialId)}`,
      { method: 'DELETE' }
    ),

  materialFileUrl: (materialId: string, download = false) =>
    `/api/materials/${encodeURIComponent(materialId)}/file${download ? '?download=1' : ''}`,

  listPyqPapers: async (filters: { subjectId?: string; year?: number } = {}) => {
    const params = new URLSearchParams();
    if (filters.subjectId) params.set('subjectId', filters.subjectId);
    if (filters.year) params.set('year', String(filters.year));
    const suffix = params.toString();
    const data = await jsonRequest<{ papers: PyqPaper[] }>(
      `/api/pyq/papers${suffix ? `?${suffix}` : ''}`
    );
    return data.papers ?? [];
  },

  uploadPyqPaper: (
    input: { file: File; subjectId: string; examYear: number; examTerm?: string },
    handlers?: UploadHandlers
  ) => {
    const form = new FormData();
    form.append('file', input.file);
    form.append('subject_id', input.subjectId);
    form.append('exam_year', String(input.examYear));
    if (input.examTerm?.trim()) form.append('exam_term', input.examTerm.trim());
    return uploadRequest<PyqPaper>('/api/pyq/papers', form, handlers);
  },

  getPyqPaper: (paperId: string) =>
    jsonRequest<PyqPaper & { questions: PyqQuestion[] }>(
      `/api/pyq/papers/${encodeURIComponent(paperId)}`
    ),

  deletePyqPaper: (paperId: string) =>
    jsonRequest<{ ok: boolean; id: string }>(
      `/api/pyq/papers/${encodeURIComponent(paperId)}`,
      { method: 'DELETE' }
    ),

  listPyqQuestions: async (filters: PyqQuestionFilters = {}) => {
    const params = new URLSearchParams();
    if (filters.subjectId) params.set('subjectId', filters.subjectId);
    if (filters.paperId) params.set('paperId', filters.paperId);
    if (filters.year) params.set('year', String(filters.year));
    if (filters.marks !== undefined) params.set('marks', String(filters.marks));
    if (filters.unitId) params.set('unitId', filters.unitId);
    if (filters.topicId) params.set('topicId', filters.topicId);
    const query = filters.query?.trim();
    if (query) params.set('query', query);
    if (filters.review) params.set('review', filters.review);
    const data = await jsonRequest<{ questions: PyqQuestion[] }>(
      `/api/pyq/questions?${params.toString()}`
    );
    return data.questions ?? [];
  },

  updatePyqQuestion: (
    questionId: string,
    patch: {
      text?: string;
      marks?: number | null;
      unitId?: string | null;
      topicId?: string | null;
      needsReview?: boolean;
    }
  ) =>
    jsonRequest<PyqQuestion>(`/api/pyq/questions/${encodeURIComponent(questionId)}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(patch),
    }),

  listPyqGroups: async (subjectId: string) => {
    const data = await jsonRequest<{ groups: PyqGroup[] }>(
      `/api/pyq/groups?subjectId=${encodeURIComponent(subjectId)}`
    );
    return data.groups ?? [];
  },

  reviewPyqGroup: (groupId: string, reviewState: PyqReviewState) =>
    jsonRequest<PyqGroup>(`/api/pyq/groups/${encodeURIComponent(groupId)}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ reviewState }),
    }),

  pyqAnalysis: (subjectId: string) =>
    jsonRequest<PyqAnalysis>(
      `/api/pyq/analysis?subjectId=${encodeURIComponent(subjectId)}`
    ),

  pyqFileUrl: (paperId: string, download = false) =>
    `/api/pyq/papers/${encodeURIComponent(paperId)}/file${download ? '?download=1' : ''}`,

  studyExplain: (subjectId: string, topicId: string, regenerate = false) =>
    jsonRequest<StudyAnswer>(
      '/api/study/explain',
      postJson({ subjectId, topicId, regenerate })
    ),

  studyAnswer: (subjectId: string, topicId: string, marks: 2 | 8 | 16, regenerate = false) =>
    jsonRequest<StudyAnswer>(
      '/api/study/answer',
      postJson({ subjectId, topicId, marks, regenerate })
    ),

  studyQuestions: (subjectId: string, unitId?: string, regenerate = false) =>
    jsonRequest<StudyAnswer>(
      '/api/study/questions',
      postJson({ subjectId, unitId: unitId ?? null, regenerate })
    ),

  studyRevision: (subjectId: string, topicId: string, regenerate = false) =>
    jsonRequest<StudyAnswer>(
      '/api/study/revision',
      postJson({ subjectId, topicId, regenerate })
    ),

  saveAnswer: (input: SavedAnswerInput) =>
    jsonRequest<SavedAnswerInfo>('/api/study/saved', postJson(input)),

  listSavedAnswers: async (subjectId: string) => {
    const data = await jsonRequest<{ answers: SavedAnswerInfo[] }>(
      `/api/study/saved?subjectId=${encodeURIComponent(subjectId)}`
    );
    return data.answers ?? [];
  },

  deleteSavedAnswer: (savedId: string) =>
    jsonRequest<{ ok: boolean }>(`/api/study/saved/${encodeURIComponent(savedId)}`, {
      method: 'DELETE',
    }),

  listChatSessions: async (subjectId: string, topicId?: string) => {
    const query = new URLSearchParams({ subjectId });
    if (topicId) query.set('topicId', topicId);
    const data = await jsonRequest<{ sessions: ChatSessionInfo[] }>(
      `/api/chat/sessions?${query.toString()}`
    );
    return data.sessions ?? [];
  },

  createChatSession: (subjectId: string, topicId: string, title?: string) =>
    jsonRequest<ChatTranscript>(
      '/api/chat/sessions',
      postJson({ subjectId, topicId, title: title ?? '' })
    ),

  getChatSession: (sessionId: string) =>
    jsonRequest<ChatTranscript>(`/api/chat/sessions/${encodeURIComponent(sessionId)}`),

  sendChatMessage: (sessionId: string, message: string, regenerate = false) =>
    jsonRequest<ChatTranscript>(
      `/api/chat/sessions/${encodeURIComponent(sessionId)}/messages`,
      postJson({ message, regenerate })
    ),

  deleteChatSession: (sessionId: string) =>
    jsonRequest<{ ok: boolean }>(`/api/chat/sessions/${encodeURIComponent(sessionId)}`, {
      method: 'DELETE',
    }),

  progressOverview: () => jsonRequest<ProgressOverview>('/api/progress'),

  subjectProgress: (subjectId: string) =>
    jsonRequest<SubjectProgress>(
      `/api/progress/subjects/${encodeURIComponent(subjectId)}`
    ),

  topicProgress: (subjectId: string, topicId: string) =>
    jsonRequest<TopicProgress>(
      `/api/progress/topics/${encodeURIComponent(topicId)}` +
        `?subjectId=${encodeURIComponent(subjectId)}`
    ),

  updateTopicProgress: (
    subjectId: string,
    topicId: string,
    status: TopicProgressStatus
  ) =>
    jsonRequest<TopicProgress>(
      `/api/progress/topics/${encodeURIComponent(topicId)}`,
      {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ subjectId, status }),
      }
    ),

  logStudyActivity: (
    subjectId: string,
    topicId: string,
    input: {
      kind: StudyActivityKind;
      minutes: number;
      note?: string;
      duplicateKey?: string;
    }
  ) =>
    jsonRequest<StudyActivityResult>(
      `/api/progress/topics/${encodeURIComponent(topicId)}/activities`,
      postJson({ subjectId, ...input })
    ),

  weakTopics: (subjectId: string) =>
    jsonRequest<WeakTopics>(
      `/api/progress/weak-topics?subjectId=${encodeURIComponent(subjectId)}`
    ),

  resetProgress: () =>
    jsonRequest<{
      ok: boolean;
      reset: {
        topicsReset: number;
        progressOverlaysCleared: number;
        studyActivitiesDeleted: number;
        practiceSessionsDeleted: number;
        examTasksReset: number;
        examPlansUpdated: number;
      };
      message: string;
    }>('/api/progress/reset', postJson({ confirm: true })),

  listExamPlans: async (subjectId?: string) => {
    const suffix = subjectId
      ? `?subjectId=${encodeURIComponent(subjectId)}`
      : '';
    const data = await jsonRequest<{ plans: ExamPlanListItem[] }>(
      `/api/exam-plans${suffix}`
    );
    return data.plans ?? [];
  },

  createExamPlan: (input: {
    subjectId: string;
    examDate: string;
    dailyMinutes: number;
    intensity: ExamIntensity;
  }) => jsonRequest<ExamPlan>('/api/exam-plans', postJson(input)),

  getExamPlan: (planId: string) =>
    jsonRequest<ExamPlan>(`/api/exam-plans/${encodeURIComponent(planId)}`),

  updateExamPlan: (
    planId: string,
    patch: {
      examDate?: string;
      dailyMinutes?: number;
      intensity?: ExamIntensity;
      status?: ExamPlan['status'];
    }
  ) =>
    jsonRequest<ExamPlan>(`/api/exam-plans/${encodeURIComponent(planId)}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(patch),
    }),

  replanExamPlan: (planId: string, reason?: string) =>
    jsonRequest<ExamPlan>(
      `/api/exam-plans/${encodeURIComponent(planId)}/replan`,
      postJson({ reason: reason ?? '' })
    ),

  updateExamPlanTask: (
    planId: string,
    taskId: string,
    status: ExamTaskStatus
  ) =>
    jsonRequest<ExamPlan>(
      `/api/exam-plans/${encodeURIComponent(planId)}/tasks/${encodeURIComponent(taskId)}`,
      {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ status }),
      }
    ),

  deleteExamPlan: (planId: string) =>
    jsonRequest<{ ok: boolean; id: string; message: string }>(
      `/api/exam-plans/${encodeURIComponent(planId)}`,
      { method: 'DELETE' }
    ),

  adminListStudents: async (filters: {
    query?: string;
    department?: string;
    semester?: string;
    status?: string;
  } = {}) => {
    const params = new URLSearchParams();
    if (filters.query?.trim()) params.set('query', filters.query.trim());
    if (filters.department?.trim()) params.set('department', filters.department.trim());
    if (filters.semester?.trim()) params.set('semester', filters.semester.trim());
    if (filters.status?.trim()) params.set('status', filters.status.trim());
    const data = await jsonRequest<{ students: any[]; total: number }>(
      `/api/admin/students?${params.toString()}`
    );
    return data;
  },

  adminBlockStudent: (
    userId: string,
    payload: { reason: string; note?: string; discloseReason?: boolean }
  ) =>
    jsonRequest<{ ok: boolean }>(
      `/api/admin/students/${encodeURIComponent(userId)}/block`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          reason: payload.reason,
          note: payload.note ?? '',
          discloseReason: payload.discloseReason ?? false,
        }),
      }
    ),

  adminUnblockStudent: (userId: string) =>
    jsonRequest<{ ok: boolean }>(
      `/api/admin/students/${encodeURIComponent(userId)}/unblock`,
      { method: 'POST' }
    ),

  adminAccountHistory: async (userId: string) => {
    const data = await jsonRequest<{ events: any[] }>(
      `/api/admin/students/${encodeURIComponent(userId)}/account-history`
    );
    return data.events ?? [];
  },
};
