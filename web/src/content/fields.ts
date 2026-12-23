// O que cada campo do ranking quer dizer. Fonte: docs/BLUEPRINT.md e a secção
// "O ranking" do README. Um campo novo no ranking.json pede uma entrada aqui.
import type { HoursBasis, SubmissionsBasis } from '../lib/data'

export interface Field {
  id: string
  label: string
  short: string // uma frase, para o "?" da tabela
  long?: string // o pormenor, para a página Method
  measured: boolean // treinado/medido com dados (true) ou uma escolha (false)
}

export const FIELDS: Field[] = [
  {
    id: 'rank',
    label: 'Rank',
    short: 'Position among the open events on this page, by score.',
    long: 'Ties break by number of cash prizes, then by the earliest deadline. Events from sources whose terms forbid republishing are ranked too, but not shown, so the public list has no gaps.',
    measured: false,
  },
  {
    id: 'score',
    label: 'Score',
    short: 'Expected prize per person per hour of work, in euros.',
    long: 'prize (EUR) ÷ predicted submissions ÷ hours × CV factor × deadline factor. With equal chances among everyone who submits, prize ÷ submissions is the expected value per person. Dividing by hours makes a 3-hour event and a 3-month contest comparable.',
    measured: false,
  },
  {
    id: 'prize',
    label: 'Prize',
    short: 'Total prize pool as the source states it, in the source currency.',
    long: 'Converted to euros only for ranking, with the European Central Bank rate of the date shown under the ranking. Dollar stablecoins count as USD. Non-cash prizes count as zero.',
    measured: false,
  },
  {
    id: 'submissions',
    label: 'Predicted submissions',
    short: 'How many people will actually submit, predicted by a LightGBM model.',
    long: 'Most people who register never submit. A LightGBM model trained on 2,130 finished events (Topcoder and Hackster) predicts the submissions/registrants ratio from size, source, duration and prize. On a held-out temporal test set of 426 events it is off by 8.60 submissions on average, against 11.26 for the per-source median. Registrants have a floor of 30, because they keep growing until the deadline.',
    measured: true,
  },
  {
    id: 'hours',
    label: 'Hours',
    short: 'Estimated hours of work for a competitive entry.',
    long: 'In-person events: the event duration, between 3 and 48 hours. Online hackathons: 25 hours. ML competitions: 40 hours. These are rules, not measurements. When the event text supports it, the LLM extraction replaces them with an estimate backed by a quote.',
    measured: false,
  },
  {
    id: 'cv',
    label: 'CV factor',
    short: 'Bonus for organisers that weigh more on a CV. Always 1 on this public page.',
    long: '1 + 0.25 × (weight − 1), with a 1–5 weight per organiser from a private profile. The public ranking uses a generic profile, so the factor is 1 for everyone.',
    measured: false,
  },
  {
    id: 'deadline',
    label: 'Deadline',
    short: 'The date that matters: registration, else submission, else the start or end.',
    long: 'Deadline factor: 0.5 when less than 2 days are left, because there is no time to build something good. The private profile also lowers events whose deadline falls on an exam day.',
    measured: false,
  },
  {
    id: 'p_win',
    label: 'P(any prize)',
    short: 'Number of cash prizes ÷ predicted submissions, capped at 100%.',
    long: 'A rough chance of winning something if every entry were equally good. Shown only when the source states the number of cash prizes.',
    measured: false,
  },
  {
    id: 'format',
    label: 'Where',
    short: 'Online, in person or hybrid, and the city for in-person events.',
    long: 'This page uses a profile based in Lisbon: in-person events elsewhere are not eligible and do not appear.',
    measured: false,
  },
]

export const FIELD = Object.fromEntries(FIELDS.map((f) => [f.id, f])) as Record<string, Field>

export const SUBMISSIONS_BASIS: Record<SubmissionsBasis, string> = {
  model: 'LightGBM model of competition',
  ml_median: 'median ratio of past ML competitions (0.336)',
  leaderboard: 'teams on the leaderboard',
  other: 'other rule',
}

export const HOURS_BASIS: Record<HoursBasis, string> = {
  event_duration: 'event duration',
  rule_online: 'rule for online events',
  rule_ml: 'rule for ML competitions',
  llm: 'LLM extraction, with a quote',
  other: 'other rule',
}

export const DEADLINE_KIND: Record<string, string> = {
  registration: 'registration closes',
  submission: 'submissions close',
  start: 'event starts',
  end: 'event ends',
}

export const FORMAT: Record<string, string> = {
  remote: 'Online',
  in_person: 'In person',
  hybrid: 'Hybrid',
}
