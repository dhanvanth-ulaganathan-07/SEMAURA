import type { Block, Discipline, StudyMode, Subject, Topic, Unit } from './types';

export const STUDY_MODES: { id: StudyMode; label: string; hint: string }[] = [
  { id: 'learn', label: 'Learn Concept', hint: 'Understand the idea from first principles' },
  { id: 'two', label: '2-Mark Answer', hint: 'The precise short answer' },
  { id: 'eight', label: '8-Mark Answer', hint: 'Structured medium-length answer' },
  { id: 'sixteen', label: '16-Mark Answer', hint: 'Full long-form exam answer' },
  { id: 'questions', label: 'Important Questions', hint: 'Predicted questions for this unit' },
  { id: 'revision', label: 'Last-Minute Revision', hint: 'The final pass before the hall' },
  { id: 'quiz', label: 'Quiz Me', hint: 'Recall practice with model answers' },
  { id: 'ask', label: 'Ask AI', hint: 'Follow-up questions that keep this topic in context' },
];

const ROMAN = ['I', 'II', 'III', 'IV', 'V', 'VI', 'VII', 'VIII'];

function lower(value: string) {
  return value.charAt(0).toLowerCase() + value.slice(1);
}

function unitRoman(subject: Subject, unit: Unit) {
  const index = subject.units.findIndex((item) => item.id === unit.id);
  return ROMAN[index] ?? String(index + 1);
}

export function definitionOf(topic: Topic, subject: Subject, unit: Unit) {
  return `${topic.title} is the part of ${lower(subject.name)} that describes how problems in ${lower(
    unit.title
  )} are represented, constrained and solved. It names both the method and the properties that the method preserves, which is why it can be examined as a two-mark definition or extended into a full discussion.`;
}

function equationFor(discipline: Discipline): { lines: string[]; note: string } {
  switch (discipline) {
    case 'algorithms':
      return {
        lines: ['T(n) = 2T(n/2) + O(n)', '⇒ T(n) = O(n log n)', 'Work per level: O(n), levels: log₂ n'],
        note: 'The recurrence you should be able to write from memory for a balanced divide-and-conquer step.',
      };
    case 'data':
      return {
        lines: ['R ⋈ S = σ (R × S)', '|R ⋈ S| ≤ |R| × |S|', 'Cost ≈ pages read + pages written'],
        note: 'Relational join expressed through the Cartesian product, then filtered by the join predicate.',
      };
    case 'systems':
      return {
        lines: ['CPU utilisation = busy time / total time', 'Throughput = completed processes / unit time', 'Waiting time = turnaround − burst'],
        note: 'The three scheduling measures that most numerical questions are built from.',
      };
    default:
      return {
        lines: ['|A ∪ B| = |A| + |B| − |A ∩ B|', 'n! / (n − r)! permutations of r from n', 'a ≡ b (mod m) ⇔ m | (a − b)'],
        note: 'Counting and congruence identities that reappear across the paper.',
      };
  }
}

function codeFor(discipline: Discipline): { language: string; lines: string[]; caption: string } | null {
  if (discipline === 'algorithms') {
    return {
      language: 'pseudocode',
      caption: 'A single recursive step, written the way examiners expect to see it.',
      lines: [
        'solve(input, n):',
        '  if n <= 1: return input',
        '  left  = solve(first half of input)',
        '  right = solve(second half of input)',
        '  return combine(left, right)',
      ],
    };
  }
  if (discipline === 'data') {
    return {
      language: 'sql',
      caption: 'The same idea expressed as a query you can write in the exam.',
      lines: [
        'SELECT u.title, COUNT(t.id) AS topics',
        'FROM units u',
        'JOIN topics t ON t.unit_id = u.id',
        'GROUP BY u.title',
        'ORDER BY topics DESC;',
      ],
    };
  }
  if (discipline === 'systems') {
    return {
      language: 'c',
      caption: 'The minimal critical-section pattern — reproduce it exactly.',
      lines: [
        'wait(mutex);',
        '/* critical section */',
        'signal(mutex);',
        '/* remainder section */',
      ],
    };
  }
  return null;
}

function workedExample(subject: Subject, unit: Unit, topic: Topic): Block[] {
  const blocks: Block[] = [
    {
      kind: 'text',
      text: `Take a small instance, small enough to finish by hand. Fix the inputs, apply one rule at a time, and write down the intermediate state after each step. The moment a step feels obvious is usually the moment marks are lost, because the examiner wants the state written down, not assumed.`,
    },
  ];
  const code = codeFor(subject.discipline);
  if (subject.discipline === 'math') {
    blocks.push({ kind: 'equation', lines: equationFor(subject.discipline).lines, note: equationFor(subject.discipline).note });
  } else if (code) {
    blocks.push({ kind: 'code', language: code.language, lines: code.lines, caption: code.caption });
  }
  blocks.push({
    kind: 'text',
    text: `Now change one input and repeat. If ${lower(topic.title)} is understood rather than memorised, the second run should take half the time of the first and produce a visibly different intermediate state. If it does not, the rule is still unclear — go back to the step list, not to the worked example.`,
  });
  return blocks;
}

function learnContent(subject: Subject, unit: Unit, topic: Topic): Block[] {
  return [
    {
      kind: 'lead',
      text: `${topic.title} looks larger than it is. Once you can separate what it does from how it is written down, the rest of ${unit.title} falls into place.`,
    },
    {
      kind: 'callout',
      label: 'The one-sentence version',
      text: `${topic.title} is studied because it gives you a repeatable way to reason about ${lower(
        unit.title
      )}. Examiners test three things: that you can state the method, apply it to a small case, and recognise where it stops working.`,
    },
    { kind: 'heading', text: 'Where it sits in the unit', meta: `Unit ${unitRoman(subject, unit)}` },
    {
      kind: 'text',
      text: `${unit.title} moves from fundamentals towards application, and this topic is where the two meet. Earlier sections give you the vocabulary; this one gives you the procedure. Questions that combine the two — a definition followed by an application — are where most of the unit's marks live.`,
    },
    {
      kind: 'list',
      items: [
        `${topic.subtopics[0]}: the vocabulary you must use without hesitation.`,
        `${topic.subtopics[1]}: the case you should be able to reproduce from memory.`,
        `${topic.subtopics[2]}: the framing that turns knowledge into marks.`,
      ],
    },
    { kind: 'heading', text: 'The mechanism, step by step' },
    {
      kind: 'steps',
      items: [
        {
          title: 'State the problem precisely',
          text: `Write the input, the output and the constraint in one line each. Half of the difficulty in ${lower(topic.title)} disappears once the problem is stated in this form.`,
        },
        {
          title: 'Select the rule',
          text: `Identify which property of ${lower(unit.title)} the method relies on. If you cannot name it, you are about to apply the method in a situation where it does not hold.`,
        },
        {
          title: 'Apply it to the smallest interesting case',
          text: 'Two or three elements is enough. Small cases expose off-by-one errors and unstated assumptions that large cases hide.',
        },
        {
          title: 'Read the result against the constraint',
          text: 'Check the outcome satisfies the requirement you wrote in step one. This single sentence is worth a mark in almost every long answer.',
        },
      ],
    },
    { kind: 'heading', text: 'A worked case' },
    ...workedExample(subject, unit, topic),
    {
      kind: 'diagram',
      title: 'How the idea flows',
      nodes: ['Input', `${topic.title}\nrule applied`, 'Intermediate state', 'Verified result'],
      caption: 'Sketch this four-step flow in a long answer before you write prose. It organises the answer and earns presentation marks.',
    },
    { kind: 'heading', text: 'How it is examined' },
    {
      kind: 'table',
      head: ['Question style', 'What examiners look for', 'Typical marks'],
      rows: [
        ['Define and state a property', 'A precise first sentence and one supporting fact', '2'],
        ['Explain with an example', 'Method, one worked case, one limitation', '8'],
        ['Discuss and evaluate', 'Structure, example, comparison, judgement', '16'],
      ],
      caption: 'The same topic, asked at three different depths.',
    },
    { kind: 'heading', text: 'Mistakes that cost marks' },
    {
      kind: 'list',
      items: [
        `Writing an introduction before the definition. At two marks the definition is the answer.`,
        `Using ${lower(topic.title)} as a label without stating the rule that makes it work.`,
        'Stopping at the result instead of checking it against the constraint.',
      ],
    },
    {
      kind: 'callout',
      label: 'Before you move on',
      text: `Close this panel and write the definition of ${lower(
        topic.title
      )} from memory. Then switch to 2-Mark Answer and compare. If you needed more than two sentences, the idea is not yet yours.`,
    },
  ];
}

function twoMarkContent(subject: Subject, unit: Unit, topic: Topic): Block[] {
  return [
    { kind: 'heading', text: 'The question', meta: '2 marks · 3 minutes' },
    {
      kind: 'text',
      text: `Define ${lower(topic.title)} and state one property that makes it useful in ${lower(unit.title)}.`,
    },
    { kind: 'heading', text: 'Model answer' },
    { kind: 'text', text: definitionOf(topic, subject, unit) },
    {
      kind: 'text',
      text: `Its practical value is predictability: within ${lower(unit.title)}, the same input always produces the same class of outcome, which is what allows later topics to treat it as a dependable building block.`,
    },
    { kind: 'heading', text: 'What earns the two marks' },
    {
      kind: 'list',
      items: [
        'A precise first sentence — the definition, not a story leading to it.',
        'One property, consequence or example in the second sentence.',
        'Correct technical vocabulary, spelled the way the syllabus spells it.',
      ],
    },
    {
      kind: 'callout',
      label: "Examiner's note",
      text: 'Two marks do not need an introduction, a diagram or a conclusion. Definition, then one supporting sentence, then stop. Extra material cannot gain marks here and costs time you need for the sixteen-mark question.',
    },
    {
      kind: 'table',
      head: ['Weak answer', 'Strong answer'],
      rows: [
        [`"${topic.title} is important and used in many places."`, `A defined term, one property, one consequence.`],
        ['A long example with no definition.', 'Definition first, example only if a mark remains.'],
        ['Hedged language ("kind of", "basically").', 'The syllabus term used exactly, once.'],
      ],
    },
  ];
}

function eightMarkContent(subject: Subject, unit: Unit, topic: Topic): Block[] {
  return [
    { kind: 'heading', text: 'The question', meta: '8 marks · 12 minutes' },
    {
      kind: 'text',
      text: `Explain ${lower(topic.title)} in detail. Support your answer with a worked example and state two limitations.`,
    },
    { kind: 'heading', text: 'How to spend the twelve minutes' },
    {
      kind: 'steps',
      items: [
        { title: '2 minutes', text: 'Definition and context. Say what problem the topic solves inside the unit.' },
        { title: '5 minutes', text: 'The mechanism, in labelled steps, plus one worked case.' },
        { title: '3 minutes', text: 'Two limitations, each with a reason rather than an adjective.' },
        { title: '2 minutes', text: 'One-sentence conclusion that answers the question as asked.' },
      ],
    },
    { kind: 'heading', text: 'Introduction' },
    {
      kind: 'text',
      text: `${topic.title} belongs to ${unit.title}, where it provides the procedure that links the definitions of the earlier topics to the applications that follow. ${definitionOf(
        topic,
        subject,
        unit
      )} The rest of this answer sets out the mechanism, illustrates it, and then states where it fails.`,
    },
    { kind: 'heading', text: 'The mechanism' },
    {
      kind: 'text',
      text: `Read the mechanism as three questions asked in order: what state are we in, what rule applies, and what does the rule change? For ${lower(
        topic.title
      )} the answer to the second question is fixed by the constraints of ${lower(
        unit.title
      )}; the skill being examined is recognising when those constraints hold.`,
    },
    {
      kind: 'list',
      ordered: true,
      items: [
        `Identify the input and the invariant that ${lower(topic.title)} preserves.`,
        'Apply one rule at a time and record the intermediate state.',
        'Terminate when the invariant can no longer be maintained, and say why.',
      ],
    },
    { kind: 'heading', text: 'Worked example' },
    ...workedExample(subject, unit, topic),
    { kind: 'heading', text: 'Limitations' },
    {
      kind: 'list',
      items: [
        `Assumption of well-formed input. When the input violates the constraints of ${lower(
          unit.title
        )}, the method must be guarded rather than applied directly.`,
        'Cost of maintaining the invariant. The clarity of the method is paid for in work that a less formal approach would skip.',
      ],
    },
    { kind: 'heading', text: 'Conclusion' },
    {
      kind: 'text',
      text: `${topic.title} is best summarised as a trade: a fixed procedure in exchange for predictable behaviour. That trade is what makes it examinable at eight marks — the examiner wants the procedure, the evidence that it works, and an honest account of its limits.`,
    },
    {
      kind: 'callout',
      label: 'Marking scheme, in practice',
      text: 'Definition 2 · Mechanism 3 · Worked example 2 · Limitations 1. If a limitation has no reason attached, it is usually not counted.',
    },
  ];
}

function sixteenMarkContent(subject: Subject, unit: Unit, topic: Topic): Block[] {
  const equation = equationFor(subject.discipline);
  const code = codeFor(subject.discipline);
  const blocks: Block[] = [
    { kind: 'heading', text: 'The question', meta: '16 marks · 25 minutes' },
    {
      kind: 'text',
      text: `Discuss ${lower(topic.title)} in detail with reference to ${lower(
        unit.title
      )}. Illustrate your answer with an example, and evaluate the approach against one alternative.`,
    },
    { kind: 'heading', text: 'Structure that scores' },
    {
      kind: 'steps',
      items: [
        { title: 'Part A · Foundations (4 marks)', text: 'Define the topic, position it in the unit, state the problem it solves.' },
        { title: 'Part B · Mechanism (5 marks)', text: 'The procedure in labelled steps, with the invariant made explicit.' },
        { title: 'Part C · Illustration (4 marks)', text: 'A worked case or diagram, followed by interpretation of the result.' },
        { title: 'Part D · Evaluation (3 marks)', text: 'Strengths, limits, and a comparison against a stated alternative.' },
      ],
    },
    { kind: 'heading', text: 'Part A · Foundations' },
    {
      kind: 'text',
      text: `Within ${unit.title}, ${lower(
        topic.title
      )} is the point where description becomes procedure. ${definitionOf(topic, subject, unit)} Stated this way, the topic is not an isolated definition but a contract: given inputs that satisfy the constraints of the unit, the method promises a defined class of outcomes.`,
    },
    { kind: 'equation', lines: equation.lines, note: equation.note },
    { kind: 'heading', text: 'Part B · The mechanism in detail' },
    {
      kind: 'text',
      text: `The mechanism is easiest to defend when written as an invariant plus a transition. The invariant states what must remain true after every step; the transition states how one step changes the state. Anything that cannot be expressed in those two sentences is commentary, and belongs later in the answer.`,
    },
    {
      kind: 'table',
      head: ['Stage', 'What is true before', 'What must be true after'],
      rows: [
        ['Initialisation', 'Input satisfies the stated constraints', 'Invariant holds trivially'],
        ['Each step', 'Invariant holds', 'Invariant restored after the transition'],
        ['Termination', 'No further transition applies', 'Invariant implies the required result'],
      ],
      caption: 'Use this table to organise Part B in four minutes.',
    },
    { kind: 'heading', text: 'Part C · Illustration' },
    ...workedExample(subject, unit, topic),
    code
      ? ({ kind: 'code', language: code.language, lines: code.lines, caption: code.caption } as Block)
      : { kind: 'diagram', title: 'The model in four stages', nodes: ['Given', 'Rule', 'Derived state', 'Conclusion'] },
    {
      kind: 'diagram',
      title: 'Where the topic sits in the unit',
      nodes: [`${unit.title}`, 'Definitions', `${topic.title}`, 'Applications'],
      caption: 'A positioning diagram like this takes ninety seconds and reliably earns presentation credit.',
    },
    { kind: 'heading', text: 'Part D · Evaluation' },
    {
      kind: 'list',
      items: [
        `Strength · Predictability. ${topic.title} gives the same class of outcome for every admissible input, which is what allows ${lower(
          unit.title
        )} to be reasoned about formally.`,
        `Strength · Composability. The output of one application is a valid input to the next, so the method scales with the unit.`,
        'Limit · Hidden cost. The invariant must be maintained at every step; exam answers that mention the cost but not who pays it lose the evaluation mark.',
        'Limit · Narrow domain. Outside the stated constraints the method needs a guard or a different procedure entirely.',
      ],
    },
    {
      kind: 'text',
      text: `Compared with an ad hoc approach, ${lower(
        topic.title
      )} trades flexibility for guarantees. That is usually the right trade inside an examination, where the marker is assessing reasoning rather than ingenuity, and it is the comparison the final paragraph should make explicit.`,
    },
    { kind: 'heading', text: 'Conclusion' },
    {
      kind: 'text',
      text: `In summary, ${lower(topic.title)} is a procedure with a stated contract: constraints in, predictable outcomes out, at the cost of maintaining an invariant. Answering at sixteen marks means showing each of those three parts, not adding more words to the two-mark version.`,
    },
    {
      kind: 'callout',
      label: 'Sixteen-mark discipline',
      text: 'Write the four part-headings before you write anything else. If the answer runs long, shorten Part C — never Part D. Evaluation is where the final marks are separated.',
    },
  ];
  return blocks;
}

function questionsContent(subject: Subject, unit: Unit): Block[] {
  const titles = unit.topics.map((topic) => topic.title);
  const pick = (index: number) => titles[index % titles.length];
  return [
    {
      kind: 'lead',
      text: `Predicted question patterns for ${unit.title}, grouped by the mark weight they usually carry. Use these for timed practice, not for memorising answers.`,
    },
    {
      kind: 'callout',
      label: 'Demonstration data',
      text: 'These questions are generated from the structure of your syllabus as a sample. A connected model would predict patterns from your university’s previous papers.',
    },
    {
      kind: 'questions',
      groups: [
        {
          marks: '2 Marks',
          items: [
            `Define ${lower(pick(0))} and state one property that makes it useful.`,
            `State two differences between ${lower(pick(1))} and ${lower(pick(2))}.`,
            `Give one example where ${lower(pick(3))} applies, and say why.`,
            `What is the significance of ${lower(pick(1))} in ${lower(unit.title)}?`,
          ],
        },
        {
          marks: '8 Marks',
          items: [
            `Explain ${lower(pick(1))} in detail with a suitable example.`,
            `Compare ${lower(pick(0))} and ${lower(pick(2))}, and state when each is preferred.`,
            `Describe the role of ${lower(pick(3))} in ${lower(unit.title)}, using a worked case.`,
          ],
        },
        {
          marks: '16 Marks',
          items: [
            `Discuss ${lower(unit.title)} in detail, using ${lower(pick(0))} and ${lower(pick(3))} as your principal examples.`,
            `Critically evaluate ${lower(pick(2))} against an alternative approach, with diagrams and an example.`,
          ],
        },
      ],
    },
    { kind: 'heading', text: 'How to practise these' },
    {
      kind: 'steps',
      items: [
        { title: 'Two-mark drill', text: 'Eight questions in sixteen minutes. Write only the definition and one property.' },
        { title: 'Eight-mark drill', text: 'One question in twelve minutes, with the four headings visible before you start.' },
        { title: 'Sixteen-mark drill', text: 'One question in twenty-five minutes. Plan for four minutes, write for twenty, review for one.' },
      ],
    },
  ];
}

function revisionContentForTopic(subject: Subject, unit: Unit, topic: Topic): Block[] {
  const equation = equationFor(subject.discipline);
  return [
    { kind: 'lead', text: `The final pass on ${topic.title}. If this is all you read before the paper, it should still be enough to earn most of the marks attached to this topic.` },
    { kind: 'heading', text: 'Five points to carry into the hall' },
    {
      kind: 'list',
      ordered: true,
      items: [
        `${topic.title} is a procedure, not a definition to be recited alone.`,
        `The constraint comes from ${lower(unit.title)} — state it before applying anything.`,
        'One worked case with visible intermediate states is worth more than three abstract sentences.',
        'Name one limitation and give the reason for it.',
        'Finish with a sentence that answers the question exactly as asked.',
      ],
    },
    { kind: 'equation', lines: equation.lines, note: equation.note },
    {
      kind: 'table',
      head: ['If asked…', 'Open with…', 'Close with…'],
      rows: [
        ['Define (2)', 'The definition sentence', 'One property'],
        ['Explain (8)', 'The problem it solves', 'One limitation'],
        ['Discuss (16)', 'The contract: constraints in, outcomes out', 'A comparison and a judgement'],
      ],
    },
    {
      kind: 'callout',
      label: 'The trap',
      text: `Most lost marks on ${lower(
        topic.title
      )} come from skipping the constraint. The method is correct; the conditions under which it is correct were never written down.`,
    },
  ];
}

function quizContent(subject: Subject, unit: Unit, topic: Topic): Block[] {
  return [
    {
      kind: 'lead',
      text: `Recall practice for ${topic.title}. Answer out loud or on paper before revealing the model answer — recognising an answer is not the same as producing one.`,
    },
    {
      kind: 'callout',
      label: 'Self-assessed practice',
      text: 'Rate each answer honestly. Your score updates the practice record in Progress; no marks are invented.',
    },
    {
      kind: 'drill',
      questions: [
        {
          prompt: `In one sentence, define ${lower(topic.title)}.`,
          answer: definitionOf(topic, subject, unit),
        },
        {
          prompt: `Name the constraint or invariant that ${lower(topic.title)} depends on in ${lower(unit.title)}.`,
          answer: `The method only guarantees its outcome while the inputs satisfy the conditions of ${lower(
            unit.title
          )}. Write that condition as the first line of any long answer, then state what remains true after each step.`,
        },
        {
          prompt: `Give one worked case where the outcome would change if the rule were applied incorrectly.`,
          answer: `Take the smallest input with two elements. Apply the rule once correctly and record the state; then apply it without the constraint. The difference in intermediate state is the answer — and it is the evidence an eight-mark question expects.`,
        },
        {
          prompt: `How would you structure an 8-mark answer on ${lower(topic.title)}?`,
          answer:
            'Definition and context (2 minutes), mechanism in labelled steps (3), one worked case (2), two limitations with reasons (2), one-sentence conclusion (1). Keep the four headings visible while writing.',
        },
      ],
    },
  ];
}

export function buildContent(subject: Subject, unit: Unit, topic: Topic, mode: StudyMode): Block[] {
  switch (mode) {
    case 'two':
      return twoMarkContent(subject, unit, topic);
    case 'eight':
      return eightMarkContent(subject, unit, topic);
    case 'sixteen':
      return sixteenMarkContent(subject, unit, topic);
    case 'questions':
      return questionsContent(subject, unit);
    case 'revision':
      return revisionContentForTopic(subject, unit, topic);
    case 'quiz':
      return quizContent(subject, unit, topic);
    default:
      return learnContent(subject, unit, topic);
  }
}

export function modeMeta(mode: StudyMode) {
  switch (mode) {
    case 'two':
      return { label: 'Two-mark answer', read: '≈ 2 min read' };
    case 'eight':
      return { label: 'Eight-mark answer', read: '≈ 6 min read' };
    case 'sixteen':
      return { label: 'Sixteen-mark answer', read: '≈ 11 min read' };
    case 'questions':
      return { label: 'Important questions', read: 'Practice set' };
    case 'revision':
      return { label: 'Last-minute revision', read: '≈ 3 min read' };
    case 'quiz':
      return { label: 'Recall practice', read: '4 prompts' };
    case 'ask':
      return { label: 'Ask AI', read: 'Conversation' };
    default:
      return { label: 'Concept lesson', read: '≈ 5 min read' };
  }
}

export function demoReply(subject: Subject, topic: Topic, unit: Unit, mode: StudyMode, message: string): string[] {
  const text = message.toLowerCase();
  if (text.includes('example') || text.includes('illustrate')) {
    return [
      `Take the smallest case that still shows the behaviour of ${lower(topic.title)}: two inputs, one rule application, one recorded intermediate state.`,
      `Write the state down rather than describing it. In ${lower(unit.title)}, the marks are usually attached to the transition, not to the final answer.`,
    ];
  }
  if (text.includes('exam') || text.includes('mark') || text.includes('paper')) {
    return [
      `For ${lower(topic.title)}, examiners tend to ask at three depths: a definition (2 marks), the mechanism with an example (8), and a discussion with evaluation (16).`,
      `At ${mode === 'sixteen' ? 'sixteen' : mode === 'eight' ? 'eight' : 'two'} marks, the shape of the answer matters as much as the content. Start from the constraint, then state what the method preserves.`,
    ];
  }
  if (text.includes('define') || text.includes('definition') || text.includes('meaning')) {
    return [
      definitionOf(topic, subject, unit),
      'Two sentences is the correct length for a two-mark definition. Anything longer belongs in an eight-mark answer.',
    ];
  }
  if (text.includes('summar') || text.includes('revise') || text.includes('revise') || text.includes('remember')) {
    return [
      `${topic.title} in one line: a fixed procedure that trades flexibility for predictable outcomes inside ${lower(unit.title)}.`,
      'Carry three things into the hall — the constraint, one worked case, and one honest limitation.',
    ];
  }
  return [
    `Here is how I would think about ${lower(topic.title)} in the context of ${lower(unit.title)}. The topic is a procedure with a contract: inputs that satisfy the unit's constraints produce a predictable class of outcomes.`,
    `Start from that contract, apply the rule once to a small case, and check the result against the constraint. That sequence answers a two-mark question, and it is also the skeleton of a sixteen-mark one.`,
    'Switch the study mode above if you want the same idea at a different depth — the 8-mark and 16-mark views show how the structure changes.',
  ];
}
