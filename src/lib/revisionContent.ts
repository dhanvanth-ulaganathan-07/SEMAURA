import type { Block, Discipline, RevisionType, Subject } from './types';

function unitWeight(index: number) {
  return ['14–18', '12–16', '10–14', '12–16', '8–12'][index % 5];
}

function lower(value: string) {
  return value.charAt(0).toLowerCase() + value.slice(1);
}

function keywordSet(subject: Subject, topicTitle: string) {
  const base = lower(topicTitle)
    .replace(/[^a-z0-9 ]/gi, '')
    .split(' ')
    .filter((word) => word.length > 3);
  const disciplineTerms: Record<Discipline, string[]> = {
    algorithms: ['complexity', 'invariant', 'recurrence'],
    systems: ['state', 'scheduling', 'overhead'],
    data: ['schema', 'dependency', 'consistency'],
    math: ['definition', 'proof', 'closure'],
  };
  return [...base.slice(0, 2), ...disciplineTerms[subject.discipline]].slice(0, 4);
}

function formulaSheet(subject: Subject): Block[] {
  const formulas: Record<Discipline, { lines: string[]; note: string }> = {
    algorithms: {
      lines: [
        'T(n) = 2T(n/2) + O(n) → O(n log n)',
        'Master theorem: T(n) = aT(n/b) + f(n)',
        'Balanced tree height: h = ⌊log₂ n⌋',
        'Hash load factor: α = n / m',
      ],
      note: 'Write the recurrence and its solution on one line each; examiners award the solution only if the recurrence is stated.',
    },
    systems: {
      lines: [
        'CPU utilisation = busy time / total time',
        'Turnaround = completion − arrival',
        'Waiting time = turnaround − burst time',
        'Effective access time = (1 − p) × hit + p × miss',
      ],
      note: 'Scheduling and memory numericals almost always reduce to these four relations.',
    },
    data: {
      lines: [
        'R ⋈ S = σ_condition(R × S)',
        'Armstrong’s axioms: reflexivity, augmentation, transitivity',
        'B+ tree order m: ⌈m/2⌉ to m children per internal node',
        'Conflict serialisable ⇔ precedence graph is acyclic',
      ],
      note: 'The precedence graph test is the fastest way to earn the transaction-marks.',
    },
    math: {
      lines: [
        '|A ∪ B| = |A| + |B| − |A ∩ B|',
        'P(n, r) = n! / (n − r)!',
        'C(n, r) = n! / (r!(n − r)!)',
        'a ≡ b (mod m) ⇔ m divides (a − b)',
      ],
      note: 'Count the complement when the direct count has too many cases.',
    },
  };
  const set = formulas[subject.discipline];
  return [
    { kind: 'lead', text: `Every relation used across ${subject.name}, collected on one page. Learn the form, not the letters.` },
    { kind: 'equation', lines: set.lines, note: set.note },
    {
      kind: 'table',
      head: ['Formula', 'Use it when', 'Watch for'],
      rows: [
        [set.lines[0].split('→')[0].trim(), 'A question asks for a bound, cost or count', 'Stating it without the condition'],
        [set.lines[1].split(':')[0].trim(), 'A numerical question gives you values', 'Unit mismatch between time and cost'],
        [set.lines[2].split(':')[0].trim(), 'A structure or sequence is mentioned', 'Off-by-one in the boundary case'],
      ],
    },
    {
      kind: 'callout',
      label: 'Formula discipline',
      text: 'A formula without a stated condition is half a mark. Write the condition first, then substitute.',
    },
  ];
}

function summary(subject: Subject): Block[] {
  const units = subject.units;
  return [
    {
      kind: 'lead',
      text: `The whole semester in one pass: five units, the topics that carry the marks, and the order to read them in the final 48 hours.`,
    },
    { kind: 'heading', text: 'The semester in five moves' },
    {
      kind: 'steps',
      items: units.slice(0, 5).map((unit, index) => ({
        title: `Unit ${['I', 'II', 'III', 'IV', 'V'][index]} · ${unit.title}`,
        text: `${unit.topics
          .slice(0, 3)
          .map((topic) => topic.title)
          .join(', ')} — start with the first, because the others assume its vocabulary.`,
      })),
    },
    { kind: 'heading', text: 'Where the marks sit' },
    {
      kind: 'table',
      head: ['Unit', 'Highest-yield topics', 'Usual weight'],
      rows: units.map((unit, index) => [
        unit.title,
        unit.topics
          .slice(0, 2)
          .map((topic) => topic.title)
          .join(' · '),
        `${unitWeight(index)} marks`,
      ]),
      caption: 'Weights are a demonstration estimate, not a prediction from your university’s papers.',
    },
    {
      kind: 'callout',
      label: 'If time is short',
      text: `Read only ${units[0]?.title ?? 'the first unit'} and ${
        units[1]?.title ?? 'the second unit'
      }. Together they usually carry more than half the paper, and every later unit assumes them.`,
    },
  ];
}

function definitions(subject: Subject): Block[] {
  const topics = subject.units.flatMap((unit) => unit.topics).slice(0, 8);
  return [
    {
      kind: 'lead',
      text: `Definitions written the way they should appear in a two-mark answer: one precise sentence, one supporting property.`,
    },
    {
      kind: 'keywords',
      items: topics.map((topic, index) => ({
        term: topic.title,
        meaning: `${topic.title} is the part of ${lower(subject.name)} that specifies how problems in ${
          subject.units[Math.min(index, subject.units.length - 1)].title
        } are represented and solved, together with the properties the method preserves.`,
      })),
    },
    {
      kind: 'callout',
      label: 'Use them as openers',
      text: 'Each definition is designed to be the first sentence of a longer answer. Do not add an introduction before it.',
    },
  ];
}

function keywordMap(subject: Subject): Block[] {
  const topics = subject.units.flatMap((unit) => unit.topics).slice(0, 10);
  return [
    {
      kind: 'lead',
      text: `The vocabulary that signals you know the topic. One well-placed keyword per paragraph is enough; a list of them is not an answer.`,
    },
    {
      kind: 'table',
      head: ['Topic', 'Keywords to use', 'Where they earn marks'],
      rows: topics.map((topic) => [
        topic.title,
        keywordSet(subject, topic.title).join(', '),
        'Definition opener and the evaluation paragraph',
      ]),
    },
    { kind: 'heading', text: 'Using keywords without sounding memorised' },
    {
      kind: 'list',
      items: [
        'Put the keyword in a sentence that also states a condition — "conflict serialisable, provided the precedence graph has no cycle".',
        'Use one keyword per paragraph. Three in a sentence reads as a list, not an argument.',
        'Spell terms the way the syllabus does; markers scan for the exact word.',
      ],
    },
  ];
}

export function revisionContent(subject: Subject, type: RevisionType): Block[] {
  switch (type) {
    case 'formula':
      return formulaSheet(subject);
    case 'definitions':
      return definitions(subject);
    case 'keywords':
      return keywordMap(subject);
    default:
      return summary(subject);
  }
}

export function revisionTypeLabel(type: RevisionType) {
  switch (type) {
    case 'formula':
      return 'Formula sheet';
    case 'definitions':
      return 'Definitions';
    case 'keywords':
      return 'Keyword map';
    default:
      return 'Last-minute summary';
  }
}
