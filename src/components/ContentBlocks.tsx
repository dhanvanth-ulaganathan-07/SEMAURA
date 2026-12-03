import { useEffect, useRef, useState } from 'react';
import type { Block, StudySection } from '../lib/types';
import { useStore } from '../lib/store';

function Drill({ questions, subjectId }: { questions: { prompt: string; answer: string }[]; subjectId: string }) {
  const { recordQuiz } = useStore();
  const [revealed, setRevealed] = useState<Record<number, boolean>>({});
  const [outcome, setOutcome] = useState<Record<number, 'got' | 'review'>>({});
  const completed = useRef(false);

  const answered = Object.keys(outcome).length;
  const score = Object.values(outcome).filter((value) => value === 'got').length;
  const done = questions.length > 0 && answered === questions.length;

  useEffect(() => {
    if (done && !completed.current) {
      completed.current = true;
      recordQuiz(subjectId, score, questions.length);
    }
  }, [done, score, questions.length, recordQuiz, subjectId]);

  const reset = () => {
    completed.current = false;
    setOutcome({});
    setRevealed({});
  };

  return (
    <div className="drill">
      <div className="drill-head">
        <span className="label">Recall drill</span>
        <span className="drill-count">
          {answered} of {questions.length} answered{answered > 0 ? ` · ${score} recalled` : ''}
        </span>
      </div>
      <div className="bar thin">
        <span className="bar-fill violet" style={{ width: `${questions.length ? (answered / questions.length) * 100 : 0}%` }} />
      </div>

      <ol className="drill-list">
        {questions.map((question, index) => (
          <li key={index} className="drill-item">
            <p className="drill-prompt">
              <span className="drill-index">{String(index + 1).padStart(2, '0')}</span>
              {question.prompt}
            </p>
            {revealed[index] ? (
              <>
                <p className="drill-answer">{question.answer}</p>
                {outcome[index] ? (
                  <p className={`drill-outcome ${outcome[index]}`}>
                    {outcome[index] === 'got' ? 'Marked as recalled.' : 'Kept for another pass.'}
                  </p>
                ) : (
                  <div className="drill-actions">
                    <button type="button" className="btn ghost sm" onClick={() => setOutcome((prev) => ({ ...prev, [index]: 'got' }))}>
                      Got it
                    </button>
                    <button type="button" className="btn ghost sm" onClick={() => setOutcome((prev) => ({ ...prev, [index]: 'review' }))}>
                      Review again
                    </button>
                  </div>
                )}
              </>
            ) : (
              <button type="button" className="text-btn" onClick={() => setRevealed((prev) => ({ ...prev, [index]: true }))}>
                Reveal model answer
              </button>
            )}
          </li>
        ))}
      </ol>

      {done && (
        <div className="drill-result">
          <div>
            <p className="label">Session result</p>
            <p className="drill-score">
              {score} / {questions.length} recalled
            </p>
          </div>
          <button type="button" className="btn ghost sm" onClick={reset}>
            Practise again
          </button>
        </div>
      )}
    </div>
  );
}

export default function ContentBlocks({ blocks, subjectId }: { blocks: Block[]; subjectId: string }) {
  return (
    <div className="prose">
      {blocks.map((block, index) => {
        switch (block.kind) {
          case 'lead':
            return (
              <p key={index} className="lead">
                {block.text}
              </p>
            );
          case 'heading':
            return (
              <div key={index} className="content-heading">
                <h3>{block.text}</h3>
                {block.meta && <span className="content-meta">{block.meta}</span>}
              </div>
            );
          case 'text':
            return <p key={index}>{block.text}</p>;
          case 'list':
            return block.ordered ? (
              <ol key={index} className="bullets ordered">
                {block.items.map((item, itemIndex) => (
                  <li key={itemIndex}>{item}</li>
                ))}
              </ol>
            ) : (
              <ul key={index} className="bullets">
                {block.items.map((item, itemIndex) => (
                  <li key={itemIndex}>{item}</li>
                ))}
              </ul>
            );
          case 'steps':
            return (
              <ol key={index} className="step-list">
                {block.items.map((item, itemIndex) => (
                  <li key={itemIndex}>
                    <span className="step-num">{String(itemIndex + 1).padStart(2, '0')}</span>
                    <span className="step-body">
                      <strong>{item.title}</strong>
                      <span>{item.text}</span>
                    </span>
                  </li>
                ))}
              </ol>
            );
          case 'table':
            return (
              <figure key={index} className="table-figure">
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        {block.head.map((cell, cellIndex) => (
                          <th key={cellIndex}>{cell}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {block.rows.map((row, rowIndex) => (
                        <tr key={rowIndex}>
                          {row.map((cell, cellIndex) => (
                            <td key={cellIndex}>{cell}</td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                {block.caption && <figcaption>{block.caption}</figcaption>}
              </figure>
            );
          case 'equation':
            return (
              <div key={index} className="equation">
                <div className="equation-lines">
                  {block.lines.map((line, lineIndex) => (
                    <p key={lineIndex}>{line}</p>
                  ))}
                </div>
                {block.note && <p className="equation-note">{block.note}</p>}
              </div>
            );
          case 'code':
            return (
              <figure key={index} className="code-figure">
                <div className="code-head">
                  <span>{block.language}</span>
                  <span className="code-dots" aria-hidden="true">
                    <i />
                    <i />
                    <i />
                  </span>
                </div>
                <pre>
                  <code>
                    {block.lines.map((line, lineIndex) => (
                      <span key={lineIndex} className="code-line">
                        {line}
                      </span>
                    ))}
                  </code>
                </pre>
                {block.caption && <figcaption>{block.caption}</figcaption>}
              </figure>
            );
          case 'diagram':
            return (
              <figure key={index} className="diagram-figure">
                <p className="label">{block.title}</p>
                <div className="diagram-row">
                  {block.nodes.map((node, nodeIndex) => (
                    <div key={nodeIndex} className="diagram-node">
                      {node.split('\n').map((line, lineIndex) => (
                        <span key={lineIndex} className={lineIndex === 0 ? 'diagram-strong' : 'diagram-soft'}>
                          {line}
                        </span>
                      ))}
                    </div>
                  ))}
                </div>
                {block.caption && <figcaption>{block.caption}</figcaption>}
              </figure>
            );
          case 'callout':
            return (
              <aside key={index} className="callout">
                <p className="callout-label">{block.label}</p>
                <p>{block.text}</p>
              </aside>
            );
          case 'keywords':
            return (
              <dl key={index} className="keyword-list">
                {block.items.map((item, itemIndex) => (
                  <div key={itemIndex} className="keyword-row">
                    <dt>{item.term}</dt>
                    <dd>{item.meaning}</dd>
                  </div>
                ))}
              </dl>
            );
          case 'questions':
            return (
              <div key={index} className="question-groups">
                {block.groups.map((group, groupIndex) => (
                  <section key={groupIndex} className="question-group">
                    <div className="question-group-head">
                      <span className="marks-badge">{group.marks}</span>
                      <span className="label">Predicted pattern</span>
                    </div>
                    <ol>
                      {group.items.map((item, itemIndex) => (
                        <li key={itemIndex}>{item}</li>
                      ))}
                    </ol>
                  </section>
                ))}
              </div>
            );
          case 'questionSet':
            return (
              <div key={index} className="question-sets">
                {block.groups.map((group, groupIndex) => (
                  <section key={groupIndex} className="question-set">
                    <div className="question-set-head">
                      <span className="marks-badge">{group.marks}</span>
                      <span className="label">Practice set</span>
                    </div>
                    <ol>
                      {group.items.map((item, itemIndex) => (
                        <li key={itemIndex} className="question-set-item">
                          <span className="question-set-text">{item.question}</span>
                          {item.why && <span className="question-why">{item.why}</span>}
                        </li>
                      ))}
                    </ol>
                  </section>
                ))}
              </div>
            );
          case 'drill':
            return <Drill key={index} questions={block.questions} subjectId={subjectId} />;
          default:
            return null;
        }
      })}
    </div>
  );
}

export function AnswerSections({ sections }: { sections: StudySection[] }) {
  return (
    <div className="answer-sections">
      {sections.map((section, index) => (
        <section key={`${section.heading}-${index}`} className="answer-section">
          <h2 className="answer-heading">{section.heading}</h2>
          <ContentBlocks blocks={section.blocks} subjectId="" />
        </section>
      ))}
    </div>
  );
}
