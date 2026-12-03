import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import ContentBlocks, { AnswerSections } from '../components/ContentBlocks';
import { StatusDot, StatusPicker } from '../components/UI';
import { ApiError, api } from '../lib/api';
import { useStore } from '../lib/store';
import { buildContent, demoReply, modeMeta, STUDY_MODES } from '../lib/studyContent';
import type {
  Block,
  ChatMessageInfo,
  ChatSessionInfo,
  SavedAnswerInput,
  StudyAnswer,
  StudyMode,
} from '../lib/types';
import { allTopics, nextTopic, overallProgress, ROMAN, sortSubjectsByExam, uid } from '../lib/utils';

const MODE_MARKS: Partial<Record<StudyMode, 2 | 8 | 16>> = { two: 2, eight: 8, sixteen: 16 };

function asApiError(error: unknown): ApiError {
  if (error instanceof ApiError) return error;
  if (error instanceof Error) return new ApiError('unexpected_error', error.message, 0, true);
  return new ApiError('unexpected_error', 'Something went wrong. Try again.', 0, true);
}

function blockText(block: Block): string {
  switch (block.kind) {
    case 'lead':
    case 'text':
      return block.text;
    case 'heading':
      return block.text;
    case 'list':
      return block.items.map((item) => `- ${item}`).join('\n');
    case 'steps':
      return block.items
        .map((item, index) => `${index + 1}. ${item.title}${item.title ? ': ' : ''}${item.text}`)
        .join('\n');
    case 'table':
      return [block.head.join(' | '), ...block.rows.map((row) => row.join(' | '))].join('\n');
    case 'equation':
    case 'code':
      return block.lines.join('\n');
    case 'diagram':
      return `${block.title}: ${block.nodes.join(' -> ')}`;
    case 'callout':
      return `${block.label}: ${block.text}`;
    case 'keywords':
      return block.items.map((item) => `${item.term}: ${item.meaning}`).join('\n');
    case 'questions':
      return block.groups
        .map((group) => `${group.marks}\n${group.items.map((item) => `- ${item}`).join('\n')}`)
        .join('\n\n');
    case 'questionSet':
      return block.groups
        .map(
          (group) =>
            `${group.marks}\n${group.items
              .map((item) => `- ${item.question}${item.why ? ` (${item.why})` : ''}`)
              .join('\n')}`
        )
        .join('\n\n');
    case 'drill':
      return block.questions.map((item, index) => `${index + 1}. ${item.prompt}`).join('\n\n');
    default:
      return '';
  }
}

function answerText(answer: StudyAnswer): string {
  const head = `${answer.topicTitle ?? answer.unitTitle} — ${answer.title}`;
  const body = answer.sections
    .map(
      (section) =>
        `${section.heading}\n${section.blocks
          .map(blockText)
          .filter(Boolean)
          .join('\n')}`
    )
    .join('\n\n');
  return `${head}\n\n${body}`.trim();
}

export default function Workspace() {
  const { subjectId, topicId } = useParams();
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const { state, setTopicStatus, markStudied, logActivity } = useStore();

  const [mode, setMode] = useState<StudyMode>('learn');
  const [navOpen, setNavOpen] = useState(false);
  const [sessionsOpen, setSessionsOpen] = useState(false);
  const [questionScope, setQuestionScope] = useState<'unit' | 'subject'>('unit');
  const [copied, setCopied] = useState(false);
  const [saved, setSaved] = useState(false);

  const [answer, setAnswer] = useState<StudyAnswer | null>(null);
  const [answerError, setAnswerError] = useState<ApiError | null>(null);
  const [answerBusy, setAnswerBusy] = useState(false);

  const [sessions, setSessions] = useState<ChatSessionInfo[]>([]);
  const [session, setSession] = useState<ChatSessionInfo | null>(null);
  const [messages, setMessages] = useState<ChatMessageInfo[]>([]);
  const [chatInput, setChatInput] = useState('');
  const [chatBusy, setChatBusy] = useState(false);
  const [chatError, setChatError] = useState('');
  const [chatNotice, setChatNotice] = useState('');

  const cache = useRef(new Map<string, StudyAnswer>());
  const chatRef = useRef<HTMLDivElement | null>(null);
  const composerRef = useRef<HTMLInputElement | null>(null);
  const noticeTimer = useRef<number | null>(null);

  const ordered = useMemo(() => sortSubjectsByExam(state.subjects), [state.subjects]);
  const subject = state.subjects.find((item) => item.id === subjectId) ?? ordered[0];

  const active = useMemo(() => {
    if (!subject) return null;
    const flat = allTopics(subject);
    return flat.find((entry) => entry.topic.id === topicId) ?? nextTopic(subject);
  }, [subject, topicId]);

  const flatTopics = subject ? allTopics(subject) : [];
  const position = active ? flatTopics.findIndex((entry) => entry.topic.id === active.topic.id) : -1;
  const previous = position > 0 ? flatTopics[position - 1] : null;
  const following = position >= 0 && position < flatTopics.length - 1 ? flatTopics[position + 1] : null;
  const isReal = subject?.source === 'syllabus';

  const flashNotice = useCallback((text: string) => {
    setChatNotice(text);
    if (noticeTimer.current) window.clearTimeout(noticeTimer.current);
    noticeTimer.current = window.setTimeout(() => setChatNotice(''), 3200);
  }, []);

  const loadAnswer = useCallback(
    async (options?: { regenerate?: boolean; scope?: 'unit' | 'subject' }) => {
      if (!subject || !active || subject.source !== 'syllabus') return;
      if (mode === 'quiz' || mode === 'ask') return;
      const scope = options?.scope ?? questionScope;
      const key = `${mode}:${active.topic.id}:${scope}`;
      setCopied(false);
      setSaved(false);
      if (!options?.regenerate) {
        const cached = cache.current.get(key);
        if (cached) {
          setAnswer(cached);
          setAnswerError(null);
          setAnswerBusy(false);
          return;
        }
      }
      setAnswerBusy(true);
      setAnswerError(null);
      setAnswer(null);
      try {
        let result: StudyAnswer;
        if (mode === 'learn') {
          result = await api.studyExplain(subject.id, active.topic.id, Boolean(options?.regenerate));
        } else if (mode === 'questions') {
          result = await api.studyQuestions(
            subject.id,
            scope === 'unit' ? active.unit.id : undefined,
            Boolean(options?.regenerate)
          );
        } else if (mode === 'revision') {
          result = await api.studyRevision(subject.id, active.topic.id, Boolean(options?.regenerate));
        } else {
          result = await api.studyAnswer(
            subject.id,
            active.topic.id,
            MODE_MARKS[mode] ?? 2,
            Boolean(options?.regenerate)
          );
        }
        cache.current.set(key, result);
        setAnswer(result);
      } catch (error) {
        setAnswerError(asApiError(error));
      } finally {
        setAnswerBusy(false);
      }
    },
    [subject, active, mode, questionScope]
  );

  const openSession = useCallback(async (sessionId: string) => {
    try {
      const transcript = await api.getChatSession(sessionId);
      setSession(transcript.session);
      setMessages(transcript.messages);
      setChatError('');
      setSessionsOpen(false);
    } catch (error) {
      setChatError(asApiError(error).message);
    }
  }, []);

  useEffect(() => {
    const requested = searchParams.get('mode') as StudyMode | null;
    if (requested && STUDY_MODES.some((item) => item.id === requested)) setMode(requested);
  }, [searchParams]);

  useEffect(() => {
    if (!subject || !active) return;
    if (subject.source !== 'syllabus') {
      setAnswer(null);
      setAnswerError(null);
      setAnswerBusy(false);
      return;
    }
    if (mode === 'quiz' || mode === 'ask') {
      setAnswer(null);
      setAnswerError(null);
      setAnswerBusy(false);
      return;
    }
    void loadAnswer();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [subject?.id, active?.topic.id, mode, questionScope, isReal]);

  useEffect(() => {
    if (!subject || !active) return;
    markStudied(subject.id, active.topic.id);
    logActivity(1);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [subject?.id, active?.topic.id]);

  useEffect(() => {
    if (!subject || !active || subject.source !== 'syllabus') {
      setSessions([]);
      setSession(null);
      setMessages([]);
      setChatError('');
      setChatBusy(false);
      return;
    }
    let cancelled = false;
    setSessions([]);
    setSession(null);
    setMessages([]);
    setChatError('');
    setChatNotice('');
    api
      .listChatSessions(subject.id, active.topic.id)
      .then((list) => {
        if (cancelled) return;
        setSessions(list);
        if (list.length) void openSession(list[0].id);
      })
      .catch(() => {
        if (!cancelled) setSessions([]);
      });
    return () => {
      cancelled = true;
    };
  }, [subject?.id, active?.topic.id, isReal, openSession]);

  useEffect(() => {
    if (chatRef.current) chatRef.current.scrollTop = chatRef.current.scrollHeight;
  }, [messages, chatBusy]);

  useEffect(() => {
    if (mode === 'ask') composerRef.current?.focus();
  }, [mode, active?.topic.id]);

  useEffect(
    () => () => {
      if (noticeTimer.current) window.clearTimeout(noticeTimer.current);
    },
    []
  );

  if (!subject || !active) {
    return (
      <div className="page">
        <div className="panel panel-pad">
          <h1 className="display">No subject to study yet.</h1>
          <p className="page-sub">
            Add a subject and upload its syllabus, then return here to study topic by topic.
          </p>
          <Link className="btn primary" to="/subjects/new">
            + Add Subject
          </Link>
        </div>
      </div>
    );
  }

  const { unit, topic } = active;
  const unitPosition = subject.units.findIndex((item) => item.id === unit.id);
  const unitNumber = unit.number ?? unitPosition + 1;
  const meta = modeMeta(mode);
  const completion = overallProgress(state.subjects);

  const copyAnswer = async () => {
    if (!answer) return;
    try {
      await navigator.clipboard.writeText(answerText(answer));
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2200);
    } catch {
      setAnswerError(
        new ApiError(
          'clipboard_blocked',
          'The browser blocked the clipboard. Select the answer and copy it manually.',
          0,
          false
        )
      );
    }
  };

  const saveAnswer = async () => {
    if (!answer) return;
    const input: SavedAnswerInput = {
      subjectId: subject.id,
      topicId: topic.id,
      mode: answer.mode,
      title: answer.title,
      sections: answer.sections,
      sourceType: answer.sourceType,
      warnings: answer.warnings,
    };
    try {
      await api.saveAnswer(input);
      setSaved(true);
      flashNotice('Answer saved to this subject.');
    } catch (error) {
      setAnswerError(asApiError(error));
    }
  };

  const startNewConversation = async () => {
    if (chatBusy) return;
    if (subject.source !== 'syllabus') {
      setSession(null);
      setMessages([]);
      setChatError('');
      setChatInput('');
      flashNotice('Sample conversation cleared.');
      return;
    }
    setChatBusy(true);
    setChatError('');
    try {
      const created = await api.createChatSession(subject.id, topic.id);
      setSession(created.session);
      setMessages([]);
      setSessions((list) => [created.session, ...list]);
      setChatInput('');
      setSessionsOpen(false);
      composerRef.current?.focus();
    } catch (error) {
      setChatError(asApiError(error).message);
    } finally {
      setChatBusy(false);
    }
  };

  const send = async (raw?: string) => {
    const text = (raw ?? chatInput).trim();
    if (!text || chatBusy) return;
    setChatInput('');

    const demoBlocks: Block[] = [{ kind: 'text', text }];
    const userMessage: ChatMessageInfo = {
      id: uid('local-user'),
      role: 'user',
      text,
      sections: [{ heading: 'You', blocks: demoBlocks }],
      createdAt: new Date().toISOString(),
    };

    if (subject.source !== 'syllabus') {
      const reply: ChatMessageInfo = {
        id: uid('local-ai'),
        role: 'assistant',
        text: '',
        sections: [
          {
            heading: 'SEMAURA',
            blocks: demoReply(subject, topic, unit, mode, text).map((line) => ({
              kind: 'text' as const,
              text: line,
            })),
          },
        ],
        createdAt: new Date().toISOString(),
      };
      setMessages((current) => [...current, userMessage, reply]);
      return;
    }

    setChatBusy(true);
    setChatError('');
    setMessages((current) => [...current, userMessage]);
    try {
      let current = session;
      if (!current) {
        const created = await api.createChatSession(subject.id, topic.id);
        current = created.session;
        setSession(created.session);
        setSessions((list) => [
          created.session,
          ...list.filter((item) => item.id !== created.session.id),
        ]);
      }
      const transcript = await api.sendChatMessage(current.id, text);
      setMessages(transcript.messages);
      setSession(transcript.session);
      setSessions((list) => [
        transcript.session,
        ...list.filter((item) => item.id !== transcript.session.id),
      ]);
    } catch (error) {
      setMessages((current) => current.filter((message) => message.id !== userMessage.id));
      setChatInput(text);
      setChatError(asApiError(error).message);
    } finally {
      setChatBusy(false);
    }
  };

  const regenerateReply = async () => {
    if (!session || chatBusy) return;
    setChatBusy(true);
    setChatError('');
    try {
      const transcript = await api.sendChatMessage(session.id, '', true);
      setMessages(transcript.messages);
      setSession(transcript.session);
    } catch (error) {
      setChatError(asApiError(error).message);
    } finally {
      setChatBusy(false);
    }
  };

  const switchSubject = (nextId: string) => {
    const next = state.subjects.find((item) => item.id === nextId);
    if (!next) return;
    const first = nextTopic(next);
    if (first) navigate(`/workspace/${next.id}/${first.topic.id}`);
  };

  const needsSetup = answerError?.code === 'ai_not_configured';
  const lastIsAssistant = messages[messages.length - 1]?.role === 'assistant';

  return (
    <div className="page workspace-page">
      <header className="ws-top">
        <div>
          <p className="eyebrow">
            {subject.code} · Unit {ROMAN[unitNumber - 1] ?? unitNumber} · {unit.title}
          </p>
          <h1 className="ws-title">{topic.title}</h1>
        </div>
        <div className="ws-top-side">
          <button
            type="button"
            className="btn ghost sm topics-toggle"
            onClick={() => setNavOpen((open) => !open)}
          >
            {navOpen ? 'Hide topics' : 'Topics'}
          </button>
          <StatusPicker
            value={topic.status}
            onChange={(status) => setTopicStatus(subject.id, topic.id, status)}
            compact
          />
          <Link className="btn ghost sm" to={`/subjects/${subject.id}`}>
            Syllabus
          </Link>
        </div>
      </header>

      <div className={`ws ${navOpen ? 'nav-open' : ''}`}>
        <aside className="ws-nav" aria-label="Units and topics">
          <div className="ws-nav-head">
            <span className="label">Subject</span>
            <select
              className="input select tiny"
              value={subject.id}
              onChange={(event) => switchSubject(event.target.value)}
            >
              {state.subjects.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name}
                </option>
              ))}
            </select>
            <div className="ws-nav-progress">
              <span>{completion}% semester</span>
              <span>{subject.units.length} units</span>
            </div>
          </div>

          <div className="ws-nav-units">
            {subject.units.map((navUnit, navIndex) => (
              <div className="ws-unit" key={navUnit.id}>
                <p className="ws-unit-title">
                  Unit{' '}
                  {ROMAN[(navUnit.number ?? navIndex + 1) - 1] ?? (navUnit.number ?? navIndex + 1)}{' '}
                  <span>{navUnit.title}</span>
                </p>
                {navUnit.topics.map((navTopic, topicIndex) => (
                  <Link
                    key={navTopic.id}
                    to={`/workspace/${subject.id}/${navTopic.id}`}
                    className={`ws-topic ${navTopic.id === topic.id ? 'active' : ''}`}
                    onClick={() => setNavOpen(false)}
                  >
                    <span className="ws-topic-index">
                      {String(navUnit.number ?? navIndex + 1)}.{topicIndex + 1}
                    </span>
                    <span className="ws-topic-name">{navTopic.title}</span>
                    <StatusDot status={navTopic.status} />
                  </Link>
                ))}
              </div>
            ))}
          </div>
        </aside>

        <section className="ws-main">
          <div className="mode-tabs" role="tablist" aria-label="Study mode">
            {STUDY_MODES.map((item) => (
              <button
                key={item.id}
                type="button"
                role="tab"
                aria-selected={mode === item.id}
                title={item.hint}
                className={`mode-tab ${mode === item.id ? 'active' : ''}`}
                onClick={() => setMode(item.id)}
              >
                {item.label}
              </button>
            ))}
          </div>

          <div className="ws-scroll">
            <div className="ws-content-head">
              <div>
                <span className="content-kicker">{meta.label}</span>
                <span className="content-kicker-soft">{meta.read}</span>
              </div>
              <div className="ws-content-side">
                {isReal && mode === 'questions' ? (
                  <div className="scope-toggle" role="group" aria-label="Question scope">
                    <button
                      type="button"
                      className={questionScope === 'unit' ? 'active' : ''}
                      onClick={() => setQuestionScope('unit')}
                    >
                      This unit
                    </button>
                    <button
                      type="button"
                      className={questionScope === 'subject' ? 'active' : ''}
                      onClick={() => setQuestionScope('subject')}
                    >
                      Whole subject
                    </button>
                  </div>
                ) : null}
                <span className={`demo-tag ${isReal ? 'live' : ''}`}>
                  {isReal ? 'Syllabus-linked AI' : 'Demonstration content'}
                </span>
              </div>
            </div>

            {!isReal ? (
              <>
                {mode === 'ask' ? (
                  <section className="ask-panel">
                    <p className="label">Ask AI</p>
                    <h2 className="ask-title">Talk through {topic.title}</h2>
                    <p>
                      The conversation keeps this subject and topic in context. Follow-ups stay here,
                      and sample replies show the shape a connected model would answer in.
                    </p>
                    <ul className="ask-prompts">
                      <li>Explain this in simpler words.</li>
                      <li>Give another example.</li>
                      <li>Make this answer suitable for 16 marks.</li>
                    </ul>
                  </section>
                ) : (
                  <ContentBlocks
                    blocks={buildContent(subject, unit, topic, mode)}
                    subjectId={subject.id}
                  />
                )}
              </>
            ) : mode === 'ask' ? (
              <section className="ask-panel">
                <p className="label">Ask AI</p>
                <h2 className="ask-title">Talk through {topic.title}</h2>
                <p>
                  Every follow-up keeps this unit and topic in context. Conversations are saved on the
                  backend, so they survive a refresh and stay separate from other subjects.
                </p>
                <ul className="ask-prompts">
                  <li>Explain the diagram in simpler words.</li>
                  <li>What is the difference between these two concepts?</li>
                  <li>Give me a solved problem.</li>
                  <li>Make this answer suitable for 16 marks.</li>
                </ul>
              </section>
            ) : mode === 'quiz' ? (
              <ContentBlocks
                blocks={buildContent(subject, unit, topic, 'quiz')}
                subjectId={subject.id}
              />
            ) : answerBusy ? (
              <div className="tutor-state" role="status">
                <p className="tutor-state-title">Preparing {meta.label.toLowerCase()}</p>
                <span className="shimmer" />
                <span className="shimmer" />
                <span className="shimmer short" />
                <p className="tutor-state-note">
                  The tutor is building the context from this unit and topic.
                </p>
              </div>
            ) : needsSetup ? (
              <section className="tutor-setup">
                <p className="label">AI tutor not configured</p>
                <h2>Connect the model to generate real answers</h2>
                <p>
                  Set <code>LLM_API_KEY</code> in <code>backend/.env</code>, keep{' '}
                  <code>LLM_BASE_URL</code> and <code>LLM_MODEL</code> as configured, then restart
                  the backend. SEMAURA does not show stand-in answers in place of generated ones.
                </p>
                <ol className="tutor-setup-steps">
                  <li>Open backend/.env.</li>
                  <li>Add LLM_API_KEY with the key for your provider.</li>
                  <li>Restart the backend and press Retry.</li>
                </ol>
                <button
                  type="button"
                  className="btn primary"
                  onClick={() => void loadAnswer({ regenerate: true })}
                >
                  Retry
                </button>
              </section>
            ) : answerError ? (
              <section className="tutor-state error">
                <p className="tutor-state-title">The tutor could not generate this</p>
                <p>{answerError.message}</p>
                <p className="tutor-state-note">
                  {answerError.status === 429
                    ? 'Wait a moment before retrying — the provider is rate limiting requests.'
                    : 'Nothing was cached, so a retry asks the model again.'}
                </p>
                <button
                  type="button"
                  className="btn ghost sm"
                  onClick={() => void loadAnswer({ regenerate: true })}
                >
                  Try again
                </button>
              </section>
            ) : answer ? (
              <article className="answer">
                <div className="answer-meta">
                  <div>
                    <p className="answer-kicker">{meta.label}</p>
                    <h2 className="answer-title">{answer.title}</h2>
                    <p className="answer-context">
                      {answer.topicTitle
                        ? `${answer.topicTitle} · Unit ${answer.unitNumber} ${answer.unitTitle}`
                        : answer.unitTitle}
                    </p>
                  </div>
                  <div className="answer-toolbar">
                    <button
                      type="button"
                      className="btn ghost sm"
                      onClick={() => void loadAnswer({ regenerate: true })}
                      disabled={answerBusy}
                    >
                      Regenerate
                    </button>
                    <button type="button" className="btn ghost sm" onClick={() => void copyAnswer()}>
                      {copied ? 'Copied' : 'Copy'}
                    </button>
                    <button type="button" className="btn ghost sm" onClick={() => void saveAnswer()}>
                      {saved ? 'Saved' : 'Save answer'}
                    </button>
                  </div>
                </div>

                <div className="answer-flags">
                  <span className="source-tag">
                    {answer.sourceType === 'general_ai_knowledge'
                      ? 'General educational knowledge'
                      : answer.sourceType}
                  </span>
                  <span className="answer-cached">
                    {answer.cached ? 'Cached for this topic' : 'Generated fresh'}
                  </span>
                </div>

                {answer.warnings.length ? (
                  <ul className="answer-warnings">
                    {answer.warnings.map((warning, index) => (
                      <li key={index}>{warning}</li>
                    ))}
                  </ul>
                ) : null}

                <AnswerSections sections={answer.sections} />
              </article>
            ) : null}

            <div className="ws-next">
              {previous ? (
                <Link className="btn ghost sm" to={`/workspace/${subject.id}/${previous.topic.id}`}>
                  Previous: {previous.topic.title}
                </Link>
              ) : (
                <span />
              )}
              {following ? (
                <Link className="btn ghost sm" to={`/workspace/${subject.id}/${following.topic.id}`}>
                  Next: {following.topic.title}
                </Link>
              ) : (
                <Link className="btn ghost sm" to={`/subjects/${subject.id}`}>
                  Back to syllabus
                </Link>
              )}
            </div>
          </div>

          <div className="ws-chat">
            <div className="chat-head">
              <div>
                <span className="label">Ask about this topic</span>
                <span className="chat-note">
                  {isReal
                    ? 'Context: this subject, unit and topic'
                    : 'Sample responses · no live model connected'}
                </span>
              </div>
              <div className="chat-actions">
                {isReal ? (
                  <button
                    type="button"
                    className="btn ghost sm"
                    onClick={() => setSessionsOpen((open) => !open)}
                  >
                    Conversations{ sessions.length ? ` (${sessions.length})` : '' }
                  </button>
                ) : null}
                <button
                  type="button"
                  className="btn ghost sm"
                  onClick={() => void startNewConversation()}
                  disabled={chatBusy}
                >
                  New conversation
                </button>
                {isReal && lastIsAssistant ? (
                  <button
                    type="button"
                    className="btn ghost sm"
                    onClick={() => void regenerateReply()}
                    disabled={chatBusy}
                  >
                    Regenerate reply
                  </button>
                ) : null}
              </div>
            </div>

            {isReal && sessionsOpen ? (
              <div className="chat-sessions">
                {sessions.length ? (
                  sessions.map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      className={`chat-session ${item.id === session?.id ? 'active' : ''}`}
                      onClick={() => void openSession(item.id)}
                    >
                      <span className="chat-session-title">{item.title}</span>
                      <span className="chat-session-meta">{item.messageCount} messages</span>
                    </button>
                  ))
                ) : (
                  <p className="chat-empty">No saved conversations for this topic yet.</p>
                )}
              </div>
            ) : null}

            <div className="chat-log" ref={chatRef}>
              {messages.length ? (
                messages.map((message) => (
                  <div
                    key={message.id}
                    className={`msg ${message.role === 'user' ? 'user' : 'ai'}`}
                  >
                    <span className="msg-role">
                      {message.role === 'user' ? 'You' : 'SEMAURA'}
                    </span>
                    <div className="msg-body">
                      {message.role === 'user' ? (
                        <p>{message.text}</p>
                      ) : (
                        <AnswerSections sections={message.sections} />
                      )}
                    </div>
                  </div>
                ))
              ) : (
                <div className="chat-empty">
                  <p className="chat-empty-title">Start with a follow-up</p>
                  <p>
                    Ask for a simpler explanation, another example, a diagram walkthrough, a solved
                    problem, or a version of the answer for 16 marks.
                  </p>
                </div>
              )}
              {chatBusy ? (
                <div className="msg ai typing">
                  <span className="msg-role">SEMAURA</span>
                  <div className="msg-body">
                    <span className="typing-line" />
                  </div>
                </div>
              ) : null}
            </div>

            {chatError ? (
              <p className="chat-error" role="alert">
                {chatError}
              </p>
            ) : null}
            {chatNotice ? <p className="chat-notice">{chatNotice}</p> : null}

            <div className="chat-suggestions">
              {[
                'Explain this in simpler words',
                'Give another example',
                'Make this suitable for 16 marks',
                'What is the difference here?',
              ].map((prompt) => (
                <button
                  key={prompt}
                  type="button"
                  className="suggestion"
                  onClick={() => void send(prompt)}
                  disabled={chatBusy}
                >
                  {prompt}
                </button>
              ))}
            </div>

            <form
              className="composer"
              onSubmit={(event) => {
                event.preventDefault();
                void send();
              }}
            >
              <input
                ref={composerRef}
                className="input"
                value={chatInput}
                onChange={(event) => setChatInput(event.target.value)}
                placeholder="Ask a follow-up about this topic..."
                aria-label="Ask a follow-up about this topic"
                disabled={chatBusy}
              />
              <button
                type="submit"
                className="btn primary"
                disabled={chatBusy || !chatInput.trim()}
              >
                Send
              </button>
            </form>
          </div>
        </section>
      </div>
    </div>
  );
}
