/**
 * Invented replies of the API for the tests, typed by its description. No screen imports this
 * file. Session S7 uses it in the unit tests and in the end-to-end tests that answer for the
 * server.
 */
import {
  Block,
  Brief,
  Checks,
  ConversationSummary,
  SessionState,
  Source,
  StreamEvent,
  Suggestion,
  Turn,
} from '../../core/api.types';

export const TURN_ID = '0b6f1c1e-2f0a-4c57-9d58-1f6f3f0c2a11';
export const CONVERSATION_ID = '5a0d7c44-93a1-4f0e-8f65-0c6b2f8d9e20';
export const QUESTION = 'What is our target on ZZRL and what drives it?';

export const session: SessionState = {
  user: {
    user_key: 'u_3f9a2c7d1b',
    display_name: 'Analyst A',
    role: 'analyst',
    side: 'sell',
    analyst_key: 'an_01',
  },
  must_change_password: false,
  expires_at: '2025-09-26T17:00:00Z',
  report_count: 208,
  speech: false,
};

export const block = (given: Partial<Block> = {}): Block => ({
  seq: 1,
  kind: 'sentence',
  text: 'The target applies 11.5x to the 2026 EBITDA estimate, up from 11.0x.',
  citations: [1],
  view: 'firm',
  labels: [],
  notice_kind: null,
  report_hit: null,
  ...given,
});

export const notice = block({
  seq: 2,
  kind: 'notice',
  text: 'One sentence was removed because it did not pass the checks.',
  citations: [],
  view: null,
  notice_kind: 'sentence_removed',
});

export const source = (given: Partial<Source> = {}): Source => ({
  no: 1,
  kind: 'passage',
  passage_id: 'RPT000123_v1_0004',
  fact_id: null,
  document_id: 'RPT000123',
  version: 1,
  title: 'ZZRL: Volume recovery supports a higher multiple',
  doc_kind: 'Company report',
  published_at: '2025-09-25T11:30:00Z',
  page_from: 3,
  page_to: 3,
  quote: 'We raise our target to $36.00 from $34.00 and apply 11.5x to our 2026 EBITDA estimate.',
  analyst_name: 'Analyst A',
  stated: { rating_name: 'Rating 1', price_target: 36, currency: 'USD', as_of: '2025-09-25' },
  current: null,
  newer_report: null,
  label: null,
  ...given,
});

export const checks: Checks = {
  prompt_attack: 'passed',
  personal_data: 'passed',
  restricted_list: 'clear',
  evidence_gate: { passed: true, top_score: 3.4, kept: 10, dropped: 40 },
  sentences: { released: 4, removed: 1 },
};

export const suggestion: Suggestion = {
  suggestion_id: 'sg_01',
  text: 'Which risks to the margin view does the report list?',
  kind: 'challenge',
};

export const starter: Suggestion = {
  suggestion_id: 'st_01',
  text: 'What changed for Sample Rail Co. this quarter?',
  kind: 'starter',
};

/** A brief of two items, the newer first: one of a report, and one of a list with no report. */
export const brief: Brief = {
  has_names: true,
  items: [
    {
      kind: 'target_change',
      company_key: 'ZZRL:XZZA',
      company_name: 'Sample Rail Co.',
      ticker: 'ZZRL',
      text: 'Sample Rail Co.: the price target changed from $36.00 to $38.00, as the report of 26 Sep 2025 states.',
      as_of: '2025-09-26',
      document_id: 'RPT000124',
      question: 'Why did the price target on Sample Rail Co. change?',
    },
    {
      kind: 'score_change',
      company_key: 'ZZRH:XZZA',
      company_name: 'Sample Rail Holdings Co.',
      ticker: 'ZZRH',
      text: 'Sample Rail Holdings Co.: the model score is -0.20, down 0.08 over one month, as of 19 Sep 2025.',
      as_of: '2025-09-19',
      document_id: null,
      question: 'What is the model score of Sample Rail Holdings Co.?',
    },
  ],
  restricted: ['ZZPL'],
};

export const turn = (given: Partial<Turn> = {}): Turn => ({
  turn_id: TURN_ID,
  conversation_id: CONVERSATION_ID,
  created_at: '2025-09-26T09:14:02Z',
  origin: 'ask',
  question: QUESTION,
  action: null,
  scope: null,
  status: 'answered',
  path: 'A',
  label: 'AI-generated summary, not a research report. Verify against the source.',
  source_line: 'From 1 report of the firm.',
  blocks: [block(), notice],
  sources: [source()],
  facts: [],
  decline: null,
  checks,
  suggestions: [suggestion],
  record_saved_at: '2025-09-26T09:15:10Z',
  ...given,
});

export const clarify: Turn['decline'] = {
  reason: 'needs_clarification',
  text: 'More than one company matches. Which one do you mean?',
  offer: {
    kind: 'clarify',
    options: [
      { label: 'Sample Rail Co. (ZZRL, XZZA)', company_key: 'ZZRL:XZZA' },
      { label: 'Sample Rail Holdings Co. (ZZRL, XZZB)', company_key: 'ZZRL:XZZB' },
    ],
  },
};

export const askAllReports: Turn['decline'] = {
  reason: 'no_evidence',
  text: 'This report does not cover that. No answer is shown from outside the report.',
  offer: { kind: 'ask_all_reports', options: [] },
};

export const conversation: ConversationSummary = {
  conversation_id: CONVERSATION_ID,
  title: QUESTION,
  started_at: '2025-09-26T09:14:02Z',
  turn_count: 1,
  document_id: null,
};

/** The events of an ended turn, in the order of the API description. */
export const eventsOf = (ended: Turn): StreamEvent[] => [
  { event: 'status', data: { step: 'checks' } },
  ...(ended.source_line
    ? [{ event: 'source_line' as const, data: { text: ended.source_line } }]
    : []),
  ...ended.sources.map((data) => ({ event: 'source' as const, data })),
  ...ended.blocks.map((data) => ({ event: 'block' as const, data })),
  ...(ended.decline ? [{ event: 'decline' as const, data: ended.decline }] : []),
  { event: 'suggestions', data: { items: ended.suggestions } },
  { event: 'done', data: ended },
];
