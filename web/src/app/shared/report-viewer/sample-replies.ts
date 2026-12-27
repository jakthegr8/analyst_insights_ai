/**
 * Replies of the server for the unit tests of session S8. The types
 * are those of contracts/openapi.yaml, so a reply that does not fit the contract does not
 * compile. Every name is invented.
 */
import type {
  Block,
  CoverageList,
  CoverageRow,
  MyList,
  ReportDetail,
  ReportFacets,
  ReportListItem,
  SessionState,
  Source,
  Turn,
} from '../../core/api.types';

export const RAIL = { company_key: 'ZZRL:XZZA', name: 'Sample Rail Co.', ticker: 'ZZRL' };
export const PIPELINES = {
  company_key: 'ZZPL:XZZA',
  name: 'Sample Pipelines Co.',
  ticker: 'ZZPL',
};

export const SESSION: SessionState = {
  user: {
    user_key: 'u_sample0p02',
    display_name: 'p02',
    role: 'analyst',
    side: 'buy',
    analyst_key: null,
  },
  must_change_password: false,
  expires_at: '2025-09-26T17:00:00Z',
  report_count: 10,
  speech: false,
};

export const REPORT: ReportDetail = {
  document_id: 'RPT000123',
  version: 1,
  title: 'ZZRL: Volume recovery supports a higher multiple',
  headline: null,
  doc_kind: 'Company report',
  published_at: '2025-09-25T22:30:00Z',
  report_date: '2025-09-25',
  company: RAIL,
  stated_company: null,
  mentioned_companies: [],
  sector: 'Transportation',
  region: 'Region A',
  report_reason: 'Earnings update',
  industry: 'Railways',
  subject: 'Company',
  frequency: null,
  series: null,
  analysts: [{ analyst_key: 'an_01', name: 'Analyst A' }],
  page_count: 5,
  has_summary: true,
  summary: {
    source: 'analyst',
    text: 'Volumes at Sample Rail Co. rose more than we forecast.',
    page_from: 1,
    page_to: 2,
  },
  key_facts: [
    { name: 'rating', value: 'Rating A', page: 1 },
    { name: 'price_target', value: '$36.00', page: 1 },
    { name: 'horizon', value: '12 months', page: 3 },
  ],
  newer_report: null,
};

export const SOURCE: Source = {
  no: 1,
  kind: 'passage',
  passage_id: 'RPT000123_v1_7',
  fact_id: null,
  document_id: 'RPT000123',
  version: 1,
  title: REPORT.title,
  doc_kind: 'Company report',
  published_at: '2025-09-25T22:30:00Z',
  page_from: 3,
  page_to: 3,
  quote: 'We raise our target to $36.00 from $34.00 and apply 11.5x to our 2026 EBITDA estimate.',
  analyst_name: 'Analyst A',
  stated: null,
  current: null,
  newer_report: null,
  label: null,
};

export const SENTENCE: Block = {
  seq: 1,
  kind: 'sentence',
  text: 'The target applies 11.5x to the 2026 EBITDA estimate.',
  citations: [1],
  view: 'firm',
  labels: [],
  notice_kind: null,
  report_hit: null,
};

export const HIT: Block = {
  seq: 1,
  kind: 'report_hit',
  text: REPORT.title,
  citations: [],
  view: null,
  labels: [],
  notice_kind: null,
  report_hit: {
    document_id: 'RPT000123',
    title: REPORT.title,
    doc_kind: 'Company report',
    published_at: '2025-09-25T22:30:00Z',
    company_names: ['Sample Rail Co.'],
    page_count: 5,
    page: 3,
    snippet: {
      pre: 'The main risks to our target are ',
      hit: 'a grain harvest below the five-year average',
      post: ', the wage talks of early 2026.',
    },
    ranker_score: 3.56,
  },
};

export const TURN: Turn = {
  turn_id: '0b6f1c1e-2f0a-4c57-9d58-1f6f3f0c2a11',
  conversation_id: '5a0d7c44-93a1-4f0e-8f65-0c6b2f8d9e20',
  created_at: '2025-09-26T09:15:02Z',
  origin: 'report',
  question: 'What is the target based on?',
  action: null,
  scope: { document_id: 'RPT000123' },
  status: 'answered',
  path: 'I',
  label: 'AI-generated summary, not a research report. Verify against the source.',
  source_line: 'From 1 report.',
  blocks: [SENTENCE],
  sources: [SOURCE],
  facts: [],
  decline: null,
  checks: {
    prompt_attack: 'passed',
    personal_data: 'passed',
    restricted_list: 'clear',
    evidence_gate: null,
    sentences: { released: 1, removed: 0 },
  },
  suggestions: [],
  record_saved_at: '2025-09-26T09:15:10Z',
};

export const FACETS: ReportFacets = {
  research_areas: ['economics', 'equity', 'ficc'],
  doc_kinds: ['Company report', 'Rates note'],
  report_reasons: ['Earnings update', 'Target change'],
  sectors: ['Transportation'],
  industries: ['Railways'],
  subjects: ['Company', 'Fund'],
  frequencies: ['Monthly'],
  series: ['Morning Note'],
  regions: ['Region A'],
  analysts: [{ analyst_key: 'an_01', name: 'Analyst A' }],
};

export const RAIL_ITEM: ReportListItem = {
  document_id: 'RPT000124',
  title: 'ZZRL: Target raised after the September traffic data',
  doc_kind: 'Company report',
  published_at: '2025-09-26T22:30:00Z',
  company_names: ['Sample Rail Co.'],
  tickers: ['ZZRL'],
  sector: 'Transportation',
  region: 'Region A',
  report_reason: 'Target change',
  industry: 'Railways',
  subject: 'Company',
  frequency: null,
  series: null,
  page_count: 3,
  has_summary: true,
};

export const RATES_ITEM: ReportListItem = {
  document_id: 'RPT000602',
  title: 'Rates: we expect a cut of 25bp',
  doc_kind: 'Rates note',
  published_at: '2025-09-26T07:00:00Z',
  company_names: [],
  tickers: [],
  sector: null,
  region: 'Region A',
  report_reason: null,
  industry: null,
  subject: null,
  frequency: null,
  series: null,
  page_count: 4,
  has_summary: false,
};

const RAIL_ROW: CoverageRow = {
  company_key: 'ZZRL:XZZA',
  company_name: 'Sample Rail Co.',
  ticker: 'ZZRL',
  sector: 'Transportation',
  restricted: false,
  rating_code: 'A',
  rating_name: 'Rating A',
  price_target: 36,
  previous_price_target: 34,
  currency: 'USD',
  last_report_at: '2025-09-26T22:30:00Z',
  last_report_id: 'RPT000124',
  analyst_key: 'an_01',
  analyst_name: 'Analyst A',
  model_score: 0.62,
};

const RESTRICTED_ROW: CoverageRow = {
  company_key: 'ZZBK:XZZA',
  company_name: 'Sample Bank Co.',
  ticker: 'ZZBK',
  sector: 'Banks',
  restricted: true,
  rating_code: null,
  rating_name: null,
  price_target: null,
  previous_price_target: null,
  currency: null,
  last_report_at: null,
  last_report_id: null,
  analyst_key: null,
  analyst_name: null,
  model_score: null,
};

export const COVERAGE: CoverageList = {
  as_of: '2025-09-25',
  model_scores_as_of: '2025-09-26',
  rows: [RESTRICTED_ROW, RAIL_ROW],
  rating_mix: [
    { rating_code: 'A', rating_name: 'Rating A', count: 1 },
    { rating_code: 'B', rating_name: 'Rating B', count: 0 },
  ],
  restricted_count: 1,
  facets: {
    sectors: ['Transportation'],
    ratings: [{ rating_code: 'A', rating_name: 'Rating A' }],
    analysts: [{ analyst_key: 'an_01', name: 'Analyst A' }],
  },
};

export const MY_LIST: MyList = { editable: true, companies: [PIPELINES] };
