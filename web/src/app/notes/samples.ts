/** Invented replies of the API for the tests of the notes, typed by its description. */
import {
  DraftDetail,
  ModelDetail,
  NavInput,
  NavResult,
  NoteDetail,
  NoteItem,
  NoteLimits,
  NoteList,
  NoteSummary,
} from '../core/api.types';

export const company = { company_key: 'zzco', name: 'Sample Copper Co.', ticker: 'ZZCO' };

export const limits: NoteLimits = {
  typed_chars: 100000,
  typed_a_day: 50,
  typed_today: 0,
  pdf_pages: 50,
  pdf_mb: 20,
  pdf_a_day: 5,
  pdf_today: 1,
  recording_minutes: 60,
  recording_mb: 60,
  recordings_a_day: 3,
  recordings_today: 0,
};

export const summary = (given: Partial<NoteSummary> = {}): NoteSummary => ({
  note_id: 'n1',
  version: 1,
  source: 'typed',
  title: 'Site visit, North Pit mine',
  kind: 'meeting',
  event_date: '2026-12-12',
  company,
  people: 'Head of mine planning',
  page_count: null,
  seconds: null,
  status: 'ready',
  reason: null,
  left_out: 0,
  restricted: false,
  erased_on: null,
  ...given,
});

export const note = (given: Partial<NoteDetail> = {}): NoteDetail => ({
  ...summary(),
  text: 'First copper in the middle of 2028.\n\nThe cash cost is $2.10 a pound.',
  parts: null,
  speakers: [],
  changed_at: '2026-12-12T10:00:00Z',
  used_by: [],
  ...given,
});

export const item = (given: Partial<NoteItem> = {}): NoteItem => ({
  ...summary(),
  excerpt: 'First copper in the middle of 2028.',
  ...given,
});

export const list = (given: Partial<NoteList> = {}): NoteList => {
  const items = given.items ?? [item()];
  return { items, deleted: [], total: items.length, limits, ...given };
};

export const quote = {
  note_id: 'n1',
  title: 'Site visit, North Pit mine',
  event_date: '2026-12-12',
  place: 'Page 14',
  quote: 'a cash cost of $2.10 a pound',
};

export const input = (name: NavInput['name'], given: Partial<NavInput> = {}): NavInput => ({
  name,
  values: [null],
  state: 'blank',
  source: null,
  proposals: [],
  ...given,
});

export const detail = (
  inputs: Partial<Record<NavInput['name'], Partial<NavInput>>> = {},
  result: NavResult | null = null,
): ModelDetail => {
  const names: NavInput['name'][] = [
    'output',
    'price',
    'unit_cost',
    'capital_spending',
    'tax_rate',
    'discount_rate',
    'net_debt',
    'shares',
  ];
  const all = names.map((name) => input(name, inputs[name]));
  return {
    model: {
      model_id: 'm1',
      version: 1,
      name: 'NAV of the North Pit mine',
      company,
      currency: 'USD',
      metal: 'Copper',
      unit: 'lb',
      first_year: 2027,
      years: 3,
      inputs: all,
      refused: [],
      created_at: '2026-12-30T10:00:00Z',
      changed_at: '2026-12-30T10:00:00Z',
    },
    waiting: all
      .filter(({ state, values }) => !['approved', 'typed'].includes(state) || values.includes(null))
      .map(({ name }) => name),
    result,
  };
};

export const result: NavResult = {
  revenue: [0, 180, 495],
  operating_cost: [0, 84, 231],
  capital_spending: [420, 180, 45],
  before_tax: [-420, -84, 219],
  tax: [0, 0, 0],
  cash_flow: [-420, -84, 219],
  nav_mine: 427.4,
  net_debt: 150,
  nav_company: 277.4,
  shares: 210,
  nav_per_share: 1.321,
  price_changes: [-20, -10, 0, 10, 20],
  rates: [6, 7, 8, 9, 10],
  sensitivity: Array.from({ length: 5 }, () => [-0.5, 0.4, 1.321, 2.2, null]),
};

export const draft = (): DraftDetail => ({
  draft: {
    draft_id: 'd1',
    created_at: '2026-12-30T10:00:00Z',
    status: 'ready',
    model: detail({
      price: { values: [4.5], state: 'typed' },
      discount_rate: { values: [8], state: 'approved', source: quote },
    }).model,
    result,
    sections: [
      {
        key: 'company',
        state: 'written',
        sentences: [{ text: 'The company builds one mine.', citations: [1] }],
      },
      { key: 'industry', state: 'no_source', sentences: [] },
      { key: 'rating_and_target', state: 'blank', sentences: [] },
      { key: 'missing', state: 'written', sentences: [] },
      { key: 'sources', state: 'written', sentences: [] },
    ],
    sources: [
      {
        no: 1,
        note_id: 'n1',
        title: 'Site visit, North Pit mine',
        event_date: '2026-12-12',
        places: ['Page 2', 'Page 12', 'Page 14'],
      },
    ],
  },
  model_changed: false,
});
