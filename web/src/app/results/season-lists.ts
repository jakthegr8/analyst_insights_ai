import { ResultsRow, ResultsSeason } from '../core/api.types';

export interface Filter {
  key: string;
  label: string;
  test: (row: ResultsRow) => boolean;
}

const guided = (row: ResultsRow, change: 'raised' | 'lowered') =>
  row.guidance === change || row.guidance === 'mixed';

export const FILTERS: Filter[] = [
  { key: 'all', label: 'All companies', test: () => true },
  { key: 'fell', label: 'EPS fell on the year', test: (r) => r.eps?.year_ago?.direction === 'below' },
  { key: 'above', label: 'EPS above our estimate', test: (r) => r.eps?.estimate?.direction === 'above' },
  { key: 'below', label: 'EPS below our estimate', test: (r) => r.eps?.estimate?.direction === 'below' },
  { key: 'raised', label: 'Guidance raised', test: (r) => guided(r, 'raised') },
  { key: 'cut', label: 'Guidance cut', test: (r) => guided(r, 'lowered') },
  { key: 'release', label: 'Company release only', test: (r) => r.release },
  { key: 'none', label: 'No report yet', test: (r) => !r.document_id },
];

export const GUIDANCE = {
  raised: 'Raised',
  lowered: 'Cut',
  mixed: 'Raised and cut',
  held: 'Held',
  given: 'Given',
};

const DRIVERS: Record<string, string> = {
  demand: 'Demand',
  prices: 'Prices',
  costs: 'Costs',
  currency: 'Exchange rates',
  weather: 'Weather',
  credit: 'Credit losses',
  deal: 'A purchase or a sale of a business',
  operations: 'Operations',
};

const count = (rows: ResultsRow[], test: (row: ResultsRow) => boolean) => rows.filter(test).length;
const companies = (n: number) => `${n} ${n === 1 ? 'company' : 'companies'}`;

export function headline(season: ResultsSeason, rows: ResultsRow[], mine: boolean): string {
  const label = season.quarters.find((one) => one.value === season.quarter)?.label ?? '';
  const reported = count(rows, (row) => !!row.document_id && !row.release);
  const released = count(rows, (row) => row.release);
  const rest = released ? `, ${released} with a company release only` : '';
  if (mine) {
    return `${label} results: ${reported} of ${companies(rows.length)} ${reported === 1 ? 'has' : 'have'} a report${rest}`;
  }
  return `${label} results: ${companies(reported)} with a report${rest}`;
}

export function epsLine(rows: ResultsRow[]): string {
  const year = (way: string) => count(rows, (row) => row.eps?.year_ago?.direction === way);
  const ours = (way: string) => count(rows, (row) => row.eps?.estimate?.direction === way);
  const without = count(rows, (row) => !!row.document_id && !row.release && !row.eps?.estimate);
  const level = ours('level') ? `, ${ours('level')} level` : '';
  const rest = without ? `, ${without} with no estimate in the report` : '';
  return (
    `EPS rose on the year at ${companies(year('above'))} and fell at ${year('below')}. ` +
    `Against our estimate: ${ours('above')} above, ${ours('below')} below${level}${rest}.`
  );
}

export interface FirstItem {
  row: ResultsRow;
  text: string;
}

/** What to read first, by fixed rules: guidance cut, the largest EPS miss, figures that disagree. */
export function readFirst(rows: ResultsRow[]): FirstItem[] {
  const missed = rows.filter((row) => (row.eps_gap_percent ?? 0) < 0);
  const worst = missed.sort((a, b) => (a.eps_gap_percent ?? 0) - (b.eps_gap_percent ?? 0))[0];
  return rows
    .map((row) => {
      const cut = guided(row, 'lowered');
      const texts = [];
      if (cut) texts.push('Guidance cut.');
      if (row === worst) {
        texts.push(`The largest EPS miss: ${row.eps?.estimate?.difference} below our estimate.`);
      }
      if (row.disagrees) {
        texts.push(
          `The ${row.release ? 'release' : 'report'} gives two figures for one change on the year.`,
        );
      };
      const rank = (cut ? 4 : 0) + (row === worst ? 2 : 0) + (row.disagrees ? 1 : 0);
      return { row, rank, text: texts.join(' ') };
    })
    .filter(({ rank }) => rank)
    .sort((a, b) => b.rank - a.rank)
    .slice(0, 4);
}

export interface SharedReason {
  text: string;
  names: string[];
}

/** The kinds of cause that two companies or more have in common, the most frequent first. */
export function sharedReasons(rows: ResultsRow[]): SharedReason[] {
  const groups = new Map<string, SharedReason>();
  for (const row of rows) {
    for (const { driver, effect } of row.reasons) {
      if (!DRIVERS[driver]) continue;
      const text = `${DRIVERS[driver]} ${effect} the results.`;
      const group = groups.get(text) ?? { text, names: [] };
      if (!group.names.includes(row.company_name)) group.names.push(row.company_name);
      groups.set(text, group);
    }
  }
  return [...groups.values()]
    .filter(({ names }) => names.length > 1)
    .sort((a, b) => b.names.length - a.names.length)
    .slice(0, 4);
}

/** Excel runs a text that starts with one of these as a formula. A number keeps its sign. */
function cell(value: string | null | undefined): string {
  const text = value ?? '';
  const safe = /^[=+\-@\t\r]/.test(text) && !/^-[^\d]{0,4}[\d.,]+%?$/.test(text) ? `'${text}` : text;
  return `"${safe.replace(/"/g, '""')}"`;
}

/** The rows as a CSV file that Excel opens: with a byte order mark, so it reads UTF-8. */
export function asCsv(rows: ResultsRow[]): string {
  const gap = (value: { difference: string; direction: string } | null | undefined) =>
    value ? (value.direction === 'level' ? 'level' : `${value.difference} ${value.direction}`) : '';
  const lines = rows.map((row) => [
    row.company_name,
    row.ticker,
    row.sector,
    row.published_at?.slice(0, 10) ?? 'No report yet',
    row.document_id && (row.release ? 'Company release' : 'Report'),
    row.eps?.actual,
    row.eps?.year_ago?.text,
    gap(row.eps?.year_ago),
    row.eps?.estimate?.text,
    gap(row.eps?.estimate),
    row.revenue?.name,
    row.revenue?.actual,
    row.revenue?.estimate?.text,
    gap(row.revenue?.estimate),
    row.guidance && GUIDANCE[row.guidance],
    row.previous_price_target,
    row.price_target,
    row.reasons[0]?.text,
  ]);
  const head = [
    'Company',
    'Ticker',
    'Sector',
    'Report date',
    'Source',
    'EPS',
    'EPS a year ago',
    'EPS change on the year',
    'Our EPS estimate',
    'EPS against our estimate',
    'Revenue measure',
    'Revenue',
    'Our revenue estimate',
    'Revenue against our estimate',
    'Guidance',
    'Price target before',
    'Price target',
    'Main reason',
  ];
  return '\ufeff' + [head, ...lines].map((line) => line.map(cell).join(',')).join('\r\n') + '\r\n';
}
