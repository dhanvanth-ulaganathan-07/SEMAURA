export type TopicStatus = 'not-started' | 'learning' | 'completed';

export type Discipline = 'algorithms' | 'systems' | 'data' | 'math';

export type StudyMode = 'learn' | 'two' | 'eight' | 'sixteen' | 'questions' | 'revision' | 'quiz' | 'ask';

export type StudyMaterialType = 'pdf' | 'docx' | 'txt';

export type StudyMaterialStatus = 'processing' | 'ready' | 'failed';

export interface StudyMaterial {
  id: string;
  subjectId: string;
  subjectName: string;
  unitId: string | null;
  unitNumber: number | null;
  unitTitle: string | null;
  name: string;
  fileType: StudyMaterialType;
  mimeType: string;
  size: number;
  pageCount: number | null;
  status: StudyMaterialStatus;
  message: string;
  error: { code: string; message: string } | null;
  textChars: number;
  warnings: string[];
  preview: string;
  previewChars: number;
  hasMoreText: boolean;
  createdAt: string;
  updatedAt: string;
}

export type PyqPaperStatus = 'processing' | 'ready' | 'failed';
export type PyqGroupKind = 'exact' | 'similar';
export type PyqReviewState = 'unreviewed' | 'confirmed' | 'dismissed';

export interface PyqPaper {
  id: string;
  subjectId: string;
  subjectName: string;
  name: string;
  size: number;
  examYear: number;
  examTerm: string;
  pageCount: number | null;
  status: PyqPaperStatus;
  message: string;
  error: { code: string; message: string } | null;
  textChars: number;
  questionCount: number;
  warnings: string[];
  createdAt: string;
  updatedAt: string;
}

export interface PyqQuestion {
  id: string;
  paperId: string;
  paperName: string;
  subjectId: string;
  number: string;
  text: string;
  marks: number | null;
  section: string;
  page: number | null;
  unitId: string | null;
  unitNumber: number | null;
  unitTitle: string;
  topicId: string | null;
  topicName: string;
  mappingConfidence: number;
  needsReview: boolean;
  reviewReason: string;
  examYear: number;
  examTerm: string;
  position: number;
  createdAt: string;
  updatedAt: string;
}

export interface PyqGroupItem {
  questionId: string;
  number: string;
  text: string;
  marks: number | null;
  page: number | null;
  section: string;
  examYear: number;
  paperName: string;
  unitTitle: string;
  topicName: string;
  similarity: number;
}

export interface PyqGroup {
  id: string;
  subjectId: string;
  kind: PyqGroupKind;
  label: string;
  confidence: number;
  method: string;
  marks: number | null;
  unitTitle: string;
  topicName: string;
  reviewState: PyqReviewState;
  appearances: number;
  years: number[];
  createdAt: string;
  updatedAt: string;
  items: PyqGroupItem[];
}

export interface PyqBucket {
  label: string;
  count: number;
  value?: number | null;
}

export interface PyqRepeatSummary {
  id: string;
  label: string;
  kind: PyqGroupKind;
  appearances: number;
  years: number[];
  confidence: number;
  marks: number | null;
  unitTitle: string;
  topicName: string;
}

export interface PyqAnalysis {
  subjectId: string;
  subjectName: string;
  papersUsed: number;
  paperCount: number;
  questionCount: number;
  repeatedGroupCount: number;
  exactGroupCount: number;
  similarGroupCount: number;
  repeatedQuestionCount: number;
  unmappedCount: number;
  reviewCount: number;
  markBuckets: PyqBucket[];
  unitBuckets: PyqBucket[];
  topicBuckets: PyqBucket[];
  yearBuckets: PyqBucket[];
  years: number[];
  repeats: PyqRepeatSummary[];
  notice: string;
  isEmpty: boolean;
  generatedAt: string;
}

export interface Topic {
  id: string;
  title: string;
  subtopics: string[];
  status: TopicStatus;
  needsReview?: boolean;
}

export interface Unit {
  id: string;
  title: string;
  number?: number;
  needsReview?: boolean;
  topics: Topic[];
}

export interface SyllabusInfo {
  documentId: string;
  filename: string;
  pageCount: number | null;
  parser: 'llm' | 'heuristic' | null;
  needsOcr: boolean;
  ocrUsed: boolean;
  warnings: string[];
  requiresVerification: boolean;
  objectives: string[];
  outcomes: string[];
  referenceBooks: string[];
}

export interface Subject {
  id: string;
  name: string;
  code: string;
  semester: string;
  examDate?: string;
  discipline: Discipline;
  createdAt: string;
  units: Unit[];
  source?: 'demo' | 'syllabus';
  syllabus?: SyllabusInfo;
}

export type RevisionType = 'summary' | 'formula' | 'definitions' | 'keywords';

export interface RevisionItem {
  id: string;
  subjectId: string;
  type: RevisionType;
  title: string;
  updatedAt: string;
  revised: boolean;
}

export interface QuizRecord {
  subjectId: string;
  score: number;
  total: number;
}

export interface RecentEntry {
  subjectId: string;
  topicId: string;
  at: string;
}

export interface Profile {
  name: string;
  programme: string;
  semester: string;
}

export interface Settings {
  readingWidth: 'comfortable' | 'wide';
  reduceMotion: boolean;
  examReminders: boolean;
  autoSaveNotes: boolean;
}

export interface AppState {
  subjects: Subject[];
  revision: RevisionItem[];
  activity: { date: string; minutes: number }[];
  quiz: QuizRecord[];
  recent: RecentEntry[];
  profile: Profile;
  settings: Settings;
}

export type Block =
  | { kind: 'lead'; text: string }
  | { kind: 'heading'; text: string; meta?: string }
  | { kind: 'text'; text: string }
  | { kind: 'list'; items: string[]; ordered?: boolean }
  | { kind: 'steps'; items: { title: string; text: string }[] }
  | { kind: 'table'; head: string[]; rows: string[][]; caption?: string }
  | { kind: 'equation'; lines: string[]; note?: string }
  | { kind: 'code'; language: string; lines: string[]; caption?: string }
  | { kind: 'diagram'; title: string; nodes: string[]; caption?: string }
  | { kind: 'callout'; label: string; text: string }
  | { kind: 'keywords'; items: { term: string; meaning: string }[] }
  | { kind: 'questions'; groups: { marks: string; items: string[] }[] }
  | { kind: 'questionSet'; groups: { marks: string; items: { question: string; why: string }[] }[] }
  | { kind: 'drill'; questions: { prompt: string; answer: string }[] };

export interface StudySection {
  heading: string;
  blocks: Block[];
}

export interface StudyAnswer {
  id: string;
  subjectId: string;
  topicId: string | null;
  unitId: string | null;
  unitNumber: number | null;
  unitTitle: string;
  topicTitle: string | null;
  mode: string;
  title: string;
  sections: StudySection[];
  sourceType: string;
  warnings: string[];
  cached: boolean;
  createdAt: string;
  updatedAt: string;
}

export interface ChatSessionInfo {
  id: string;
  title: string;
  subjectId: string;
  topicId: string;
  unitId?: string | null;
  createdAt: string;
  updatedAt: string;
  messageCount: number;
}

export interface ChatMessageInfo {
  id: string;
  role: 'user' | 'assistant';
  text: string;
  sections: StudySection[];
  createdAt: string;
}

export interface ChatTranscript {
  session: ChatSessionInfo;
  messages: ChatMessageInfo[];
}

export interface SavedAnswerInput {
  subjectId: string;
  topicId: string;
  mode: string;
  title: string;
  sections: StudySection[];
  sourceType: string;
  warnings: string[];
}

export interface SavedAnswerInfo extends Omit<SavedAnswerInput, 'subjectId' | 'topicId'> {
  id: string;
  subjectId: string;
  topicId: string | null;
  unitId: string | null;
  createdAt: string;
}

export type QuestionSource = 'pyq' | 'ai_generated' | 'manual';
export type QuestionDifficulty = 'easy' | 'medium' | 'hard';
export type QuestionType =
  | 'short_answer'
  | 'descriptive'
  | 'application'
  | 'scenario'
  | 'problem_solving'
  | 'multiple_choice';
export type QuestionReviewStatus = 'pending' | 'approved' | 'rejected';

export interface QuestionBankEntry {
  id: string | null;
  subjectId: string;
  subjectName: string;
  unitId: string | null;
  unitNumber: number | null;
  unitTitle: string;
  topicId: string | null;
  topicName: string;
  subtopicName: string;
  text: string;
  marks: number | null;
  difficulty: QuestionDifficulty;
  questionType: QuestionType;
  source: QuestionSource;
  sourcePyqQuestionId: string | null;
  sourcePaperId: string | null;
  paperName: string | null;
  sourceYear: number | null;
  explanation: string;
  answerReference: string;
  options: string[];
  correctOption: string;
  reviewStatus: QuestionReviewStatus;
  createdAt: string;
  updatedAt: string;
}

export interface GeneratedQuestions {
  title: string;
  subjectId: string;
  unitId: string | null;
  unitTitle: string;
  topicId: string | null;
  topicTitle: string;
  requested: number;
  generated: number;
  saved: number;
  skipped: number;
  marks: number;
  difficulty: QuestionDifficulty;
  questionType: QuestionType;
  materialChars: number;
  materialDocuments: number;
  pyqExamples: number;
  warnings: string[];
  questions: QuestionBankEntry[];
}

export interface PracticeSetConfig {
  unitIds: string[];
  topicIds: string[];
  marks: number[];
  difficulties: QuestionDifficulty[];
  count: number;
  includePyq: boolean;
  includeGenerated: boolean;
  includeManual: boolean;
  query?: string;
}

export interface PracticeSetItem {
  questionId: string;
  position: number;
  text: string;
  marks: number | null;
  difficulty: QuestionDifficulty;
  questionType: QuestionType;
  source: QuestionSource;
  topicName: string;
  unitTitle: string;
  sourceYear: number | null;
  reviewStatus: QuestionReviewStatus;
}

export interface PracticeSet {
  id: string;
  subjectId: string;
  title: string;
  config: PracticeSetConfig;
  questionCount: number;
  createdAt: string;
  updatedAt: string;
  items: PracticeSetItem[];
}

export interface PracticeSessionInfo {
  id: string;
  setId: string | null;
  subjectId: string;
  subjectName: string;
  title: string;
  status: 'in_progress' | 'submitted';
  startedAt: string;
  submittedAt: string | null;
  updatedAt: string;
  questionCount: number;
  answeredCount: number;
}

export interface PracticeSessionQuestion {
  id: string;
  questionId: string | null;
  position: number;
  number: string;
  text: string;
  marks: number | null;
  difficulty: QuestionDifficulty;
  questionType: QuestionType;
  source: QuestionSource;
  topicName: string;
  unitTitle: string;
  sourceYear: number | null;
  options: string[];
}

export interface PracticeAnswer {
  itemId: string;
  answer: string;
  selectedOption: string;
  markedForReview: boolean;
  updatedAt: string;
}

export interface PracticeSession {
  session: PracticeSessionInfo;
  questions: PracticeSessionQuestion[];
  answers: PracticeAnswer[];
}

export interface PerformanceRow {
  label: string;
  total: number;
  attempted: number;
  correct: number;
  scorable: number;
  marksAvailable: number;
  marksObtained: number;
}

export interface PracticeRevisionItem {
  itemId: string;
  number: number;
  text: string;
  marks: number | null;
  topicName: string;
  reason: string;
}

export interface PracticeResults {
  id: string;
  sessionId: string;
  subjectId: string;
  totalQuestions: number;
  attempted: number;
  unanswered: number;
  markedForReview: number;
  mcqTotal: number;
  mcqAttempted: number;
  mcqCorrect: number;
  mcqIncorrect: number;
  scorableQuestions: number;
  marksAvailable: number;
  marksObtained: number;
  topicBreakdown: PerformanceRow[];
  difficultyBreakdown: PerformanceRow[];
  revision: PracticeRevisionItem[];
  notice: string;
  createdAt: string;
}

export interface PyqEvidenceItem {
  questionId: string;
  number: string;
  text: string;
  marks: number | null;
  year: number;
  paperName: string;
  paperId: string;
  unitId: string | null;
  unitTitle: string;
  topicId: string | null;
  topicName: string;
  appearances: number;
  years: number[];
  repeated: boolean;
  groupId: string | null;
}

export interface PyqEvidence {
  subjectId: string;
  unitId: string | null;
  topicId: string | null;
  papersUploaded: number;
  papersAnalysed: number;
  questionCount: number;
  paperCount: number;
  repeatedCount: number;
  years: number[];
  marks: number[];
  items: PyqEvidenceItem[];
  notice: string;
}

export interface SubjectCounts {
  subjectId: string;
  units: number;
  topics: number;
  subtopics: number;
  documents: number;
  materials: number;
  papers: number;
  pyqQuestions: number;
  questions: number;
  practiceSets: number;
  practiceSessions: number;
  answers: number;
  results: number;
  savedAnswers: number;
  chatSessions: number;
  generated: number;
  files: number;
}

export interface SubjectDeletion {
  ok: boolean;
  subjectId: string;
  subjectName: string;
  counts: SubjectCounts;
  filesRemoved: number;
  filesFailed: string[];
  message: string;
}

// ------------------------------------------------- Phase 4.4 intelligence
export type TopicProgressStatus =
  | 'not_started'
  | 'in_progress'
  | 'completed'
  | 'needs_revision';

export type MasteryConfidence = 'unavailable' | 'low' | 'medium' | 'high';

export type StudyActivityKind =
  | 'study'
  | 'material'
  | 'practice'
  | 'revision'
  | 'prepare'
  | 'plan';

export interface TopicPracticeStats {
  attempts: number;
  mcqAttempts: number;
  mcqScorable: number;
  mcqCorrect: number;
  mcqIncorrect: number;
  mcqUnscored: number;
  writtenAttempts: number;
  accuracy: number | null;
}

export interface MasteryEvidence {
  mcqAttempts: number;
  mcqScorable: number;
  mcqCorrect: number;
  mcqIncorrect: number;
  writtenAttempts: number;
}

export interface TopicMastery {
  score: number | null;
  confidence: MasteryConfidence;
  note: string;
  evidence: MasteryEvidence;
}

export interface TopicStudyStats {
  sessions: number;
  minutes: number;
  revisionSessions: number;
  lastStudiedAt: string | null;
  savedAnswers: number;
  hasMaterial: boolean;
}

export interface TopicProgress {
  topicId: string;
  topicName: string;
  unitId: string;
  unitNumber: number;
  unitTitle: string;
  position: number;
  status: TopicProgressStatus;
  statusLabel: string;
  weak: { isWeak: boolean; reasons: string[] };
  mastery: TopicMastery;
  practice: TopicPracticeStats;
  study: TopicStudyStats;
  recommendation: string;
}

export interface SubjectProgressUnit {
  unitId: string;
  unitNumber: number;
  unitTitle: string;
  topics: number;
  completed: number;
  inProgress: number;
  notStarted: number;
  needsRevision: number;
  weak: number;
  coverage: number;
  hasMaterial: boolean;
}

export interface SubjectProgressSummary {
  topics: number;
  completed: number;
  inProgress: number;
  notStarted: number;
  needsRevision: number;
  weak: number;
  coverage: number;
}

export interface SubjectProgressPractice extends TopicPracticeStats {
  submittedSessions: number;
}

export interface SubjectProgressStudy {
  sessions: number;
  minutes: number;
  revisionSessions: number;
  lastStudiedAt: string | null;
  materials: number;
  savedAnswers: number;
}

export interface StudyActivity {
  id: string;
  subjectId: string;
  unitId: string | null;
  topicId: string | null;
  kind: StudyActivityKind;
  minutes: number;
  note: string;
  createdAt: string;
}

export interface SubjectProgress {
  subjectId: string;
  subjectName: string;
  subjectCode: string;
  examDate: string | null;
  daysRemaining: number | null;
  summary: SubjectProgressSummary;
  units: SubjectProgressUnit[];
  topics: TopicProgress[];
  weakTopics: TopicProgress[];
  practice: SubjectProgressPractice;
  study: SubjectProgressStudy;
  activities: StudyActivity[];
  notice: string;
  generatedAt: string;
}

export interface StudyActivityResult {
  activity: StudyActivity;
  duplicate: boolean;
  progress: TopicProgress;
  notice: string;
}

export interface WeakTopics {
  subjectId: string;
  subjectName: string;
  weakTopics: TopicProgress[];
  total: number;
  notice: string;
}

export interface ProgressOverviewSubject {
  subjectId: string;
  subjectName: string;
  subjectCode: string;
  examDate: string | null;
  daysRemaining: number | null;
  coverage: number;
  topics: number;
  completed: number;
  weak: number;
  accuracy: number | null;
  studyMinutes: number;
}

export interface ProgressOverview {
  subjects: ProgressOverviewSubject[];
  overall: {
    subjects: number;
    topics: number;
    completed: number;
    mcqScorable: number;
    mcqCorrect: number;
    studyMinutes: number;
    weak: number;
    coverage: number;
    accuracy: number | null;
  };
  notice: string;
  generatedAt: string;
}

export type ExamIntensity = 'focus' | 'balanced' | 'steady';
export type ExamPlanStatus = 'active' | 'archived';
export type ExamTaskStatus = 'pending' | 'completed' | 'skipped';
export type ExamPriorityBand = 'high' | 'medium' | 'low';

export interface ExamPlanTask {
  id: string;
  day: number;
  date: string;
  unitId: string | null;
  topicId: string | null;
  unitTitle: string;
  topicTitle: string;
  priorityScore: number;
  priorityBand: ExamPriorityBand;
  minutes: number;
  activity: string;
  reason: string;
  status: ExamTaskStatus;
  completedAt: string | null;
}

export interface ExamPlanSummary {
  examDays: number;
  dailyMinutes: number;
  totalTopics: number;
  completedTopics: number;
  remainingTopics: number;
  scheduledTopics: number;
  unscheduledTopics: number;
  plannedMinutes: number;
  availableMinutes: number;
  coverage: number;
  pyqAvailable: boolean;
  pyqQuestions: number;
  pyqTopics: number;
  practiceSessions: number;
  materials: number;
  savedAnswers: number;
  planCompletion: number;
  completedTasks: number;
  pendingTasks: number;
  skippedTasks: number;
  missedSessions: number;
  remainingMinutes: number;
}

export interface ExamPlanRevision {
  id: string;
  sequence: number;
  reason: string;
  detail: Record<string, unknown>;
  createdAt: string;
}

export interface ExamPlan {
  id: string;
  subjectId: string;
  subjectName: string;
  examDate: string;
  daysRemaining: number | null;
  dailyMinutes: number;
  intensity: ExamIntensity;
  status: ExamPlanStatus;
  summary: ExamPlanSummary;
  evidence: {
    pyqAvailable: boolean;
    pyqQuestions: number;
    pyqTopics: number;
    practiceSessions: number;
    materials: number;
    savedAnswers: number;
  };
  tasks: ExamPlanTask[];
  revisions: ExamPlanRevision[];
  lastRevision: ExamPlanRevision | null;
  explanation: string;
  notice: string;
  createdAt: string;
  updatedAt: string;
}

export interface ExamPlanListItem {
  id: string;
  subjectId: string;
  subjectName: string;
  examDate: string;
  daysRemaining: number | null;
  dailyMinutes: number;
  intensity: ExamIntensity;
  status: ExamPlanStatus;
  totalTopics: number;
  completedTopics: number;
  scheduledTopics: number;
  plannedMinutes: number;
  coverage: number;
  pyqAvailable: boolean;
  createdAt: string;
  updatedAt: string;
}
