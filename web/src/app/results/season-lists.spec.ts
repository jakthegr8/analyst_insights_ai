import { ResultsRow } from '../core/api.types';
import { asCsv, epsLine, headline, named, readFirst, sharedReasons, sorted } from './season-lists';

type Gap = NonNullable<NonNullable<ResultsRow['eps']>['estimate']>;

const gap = (direction: Gap['direction'], difference = '$0.02'): Gap => ({
  text: '$0.60',
  difference,
  direction,
  good: direction === 'above',
});

export function row(name: string, values: Partial<ResultsRow> = {}): ResultsRow {
  return {
    company_key: `${name}:XZZA`,
    company_name: name,
    ticker: name,
    sector: 'Materials',
    document_id: `RPT-${name}`,
    published_at: '2025-09-12T00:00:00Z',
    release: false,
    eps: null,
    eps_gap_percent: null,
    revenue: null,
    guidance: null,
    price_target: null,
    previous_price_target: null,
    target_change: null,
    reasons: [],
    disagrees: false,
    ...values,
  };
}

const eps = (year: Gap['direction'], ours: Gap['direction'] | null) => ({
  name: 'EPS',
  actual: '$0.62',
  source: null,
  estimate: ours && gap(ours),
  consensus: null,
  year_ago: gap(year),
});

describe('the lists of the results screen', () => {
  it('counts the EPS of the companies', () => {
    const rows = [
      row('ZZA', { eps: eps('above', 'above') }),
      row('ZZB', { eps: eps('below', null) }),
      row('ZZC', { document_id: null }),
    ];
    expect(epsLine(rows)).toBe(
      'EPS rose on the year at 1 company and fell at 1. ' +
        'Against our estimate: 1 above, 0 below, 1 with no estimate in the report.',
    );
  });

  it('counts a company release apart from the reports', () => {
    const rows = [
      row('ZZA', { eps: eps('above', 'above') }),
      row('ZZB', { eps: eps('below', null), release: true }),
    ];
    const season = {
      quarters: [{ value: '2025-Q2', label: 'Q2 2025' }],
      quarter: '2025-Q2',
      rows,
      not_read: 0,
      restricted: [],
    };
    expect(headline(season, rows, false)).toBe(
      'Q2 2025 results: 1 company with a report, 1 with a company release only',
    );
    expect(epsLine(rows)).toContain('Against our estimate: 1 above, 0 below.');
    expect(asCsv(rows, 'Q2 2025')).toContain('"Company release"');
  });

  it('puts lower guidance before the largest miss, and a miss before two figures', () => {
    const rows = [
      row('ZZA', { disagrees: true }),
      row('ZZB', { eps: eps('below', 'below'), eps_gap_percent: -9 }),
      row('ZZC', { eps: eps('below', 'below'), eps_gap_percent: -2 }),
      row('ZZD', { guidance: 'mixed' }),
    ];
    expect(readFirst(rows).map(({ row: one }) => one.company_name)).toEqual(['ZZD', 'ZZB', 'ZZA']);
  });

  it('names a reason only when two companies share it', () => {
    const reason = (driver: string, effect: 'helped' | 'hurt') => ({ driver, effect, text: 'x' });
    const rows = [
      row('ZZA', { reasons: [reason('costs', 'hurt'), reason('costs', 'hurt')] }),
      row('ZZB', { reasons: [reason('demand', 'hurt'), reason('other', 'hurt')] }),
      row('ZZC', { reasons: [reason('demand', 'hurt'), reason('other', 'hurt')] }),
    ];
    expect(sharedReasons(rows)).toEqual([
      { text: 'Demand hurt the results.', names: ['ZZB', 'ZZC'] },
    ]);
  });

  it('writes no formula into the file for Excel', () => {
    const values = { ticker: '-2+3', previous_price_target: '-$0.02', price_target: 'He said "x"' };
    const csv = asCsv([row('=1+1', values)], 'Q2 2025');
    expect(csv).toContain(`"'=1+1","'-2+3"`);
    expect(csv).toContain('"-$0.02","He said ""x"""');
  });

  it('names the quarter and lower guidance in the file for Excel', () => {
    const [head, line] = asCsv([row('ZZA', { guidance: 'lowered' })], 'Q2 2025').split('\r\n');
    expect(head).toContain('"Sector","Quarter","Report date"');
    expect(line).toContain('"Materials","Q2 2025","2025-09-12"');
    expect(line).toContain('"Lowered"');
  });

  it('sorts by the difference in percent, with nothing to compare last in both directions', () => {
    const revenue = (difference: string, direction: Gap['direction']) => ({
      revenue: { ...eps('above', null), name: 'Revenue', estimate: gap(direction, difference) },
    });
    const rows = [
      row('ZZA'),
      row('ZZB', { eps_gap_percent: -9, ...revenue('10.5%', 'below') }),
      row('ZZC', { eps_gap_percent: 0, ...revenue('0.0%', 'level') }),
      row('ZZD', { eps_gap_percent: 3.3, ...revenue('9.2%', 'above') }),
      row('ZZE', { ...revenue('$4 million', 'above') }),
    ];
    const names = (sort: Parameters<typeof sorted>[1]) =>
      sorted(rows, sort).map(({ ticker }) => ticker);
    expect(names('eps-descending')).toEqual(['ZZD', 'ZZC', 'ZZB', 'ZZA', 'ZZE']);
    expect(names('eps-ascending')).toEqual(['ZZB', 'ZZC', 'ZZD', 'ZZA', 'ZZE']);
    expect(names('revenue-descending')).toEqual(['ZZD', 'ZZC', 'ZZB', 'ZZA', 'ZZE']);
    expect(names('revenue-ascending')).toEqual(['ZZB', 'ZZC', 'ZZD', 'ZZA', 'ZZE']);
    expect(names(null)).toEqual(['ZZA', 'ZZB', 'ZZC', 'ZZD', 'ZZE']);
  });

  it('finds a company by its name or its ticker', () => {
    const one = row('Sample Rail Co.', { ticker: 'ZZRL' });
    expect(['', 'rail', 'zzrl', 'sample co '].every((words) => named(one, words))).toBeTrue();
    expect(named(one, 'zinc')).toBeFalse();
  });
});
