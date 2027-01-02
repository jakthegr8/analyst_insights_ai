import { Location } from '@angular/common';
import { TestBed } from '@angular/core/testing';
import { FormsModule } from '@angular/forms';
import { provideRouter, Router, RouterModule } from '@angular/router';
import { RouterTestingHarness } from '@angular/router/testing';
import { of, throwError } from 'rxjs';

import { ResultsDetail, ResultsSeason } from '../core/api.types';
import { InViewModule } from '../core/in-view.directive';
import { PagerModule } from '../core/pager.component';
import { ANSWER_STUBS, serviceDoubles } from '../shared/report-viewer/testing';
import { GapComponent } from './gap.component';
import { ResultsDetailComponent } from './results-detail.component';
import { ResultsSeasonComponent } from './results-season.component';
import { row } from './season-lists.spec';

const SEASON: ResultsSeason = {
  quarters: [
    { value: '2025-Q2', label: 'Q2 2025' },
    { value: '2025-Q1', label: 'Q1 2025' },
  ],
  quarter: '2025-Q2',
  rows: [
    row('ZZA', { eps_gap_percent: -9, guidance: 'lowered' }),
    row('ZZB', { eps_gap_percent: 3.3, sector: 'Energy' }),
    row('ZZC', { guidance: 'lowered' }),
  ],
  not_read: 0,
  restricted: [],
};

const DETAIL: ResultsDetail = {
  document_id: 'RPT-ZZA',
  title: 'A sample report',
  published_at: '2025-09-12T00:00:00Z',
  company_name: 'ZZA',
  ticker: 'ZZA',
  quarter: '2025-Q2',
  url: null,
  release_id: null,
  quarter_label: 'Q2 2025',
  summary: 'A sample line.',
  reports: [],
  reasons: [],
  changes: [],
  figures: [],
  one_offs: [],
  conflicts: [],
  segments: null,
  watch: [
    { text: 'The first.', kind: 'event', source: 1 },
    { text: 'The second.', kind: 'risk', source: 2 },
  ],
  general_risks: [],
  guidance: [],
  history: [],
  sources: [1, 2].map((no) => ({
    no,
    document_id: 'RPT-ZZA',
    title: 'A sample report',
    published_at: '2025-09-12T00:00:00Z',
    page: no,
    quote: `Quote ${no}.`,
    url: null,
  })),
};

describe('the screens of the results', () => {
  let doubles: ReturnType<typeof serviceDoubles>;
  let harness: RouterTestingHarness;

  const root = () => harness.fixture.nativeElement as HTMLElement;
  const all = (id: string) =>
    Array.from(root().querySelectorAll<HTMLElement>(`[data-testid="${id}"]`));
  const names = () => all('results-row').map((one) => one.querySelector('a')?.textContent?.trim());
  const address = () => TestBed.inject(Router).url;

  /** The navigation, the reply, and what `ngModel` puts off. */
  async function settle(): Promise<void> {
    harness.detectChanges();
    await harness.fixture.whenStable();
    harness.detectChanges();
  }

  async function open(url: string): Promise<void> {
    harness = await RouterTestingHarness.create();
    await harness.navigateByUrl(url);
    await settle();
  }

  async function press(id: string, at = 0): Promise<void> {
    all(id)[at].click();
    await settle();
  }

  async function chooseQuarter(at: number): Promise<void> {
    const field = all('results-quarter')[0] as HTMLSelectElement;
    field.selectedIndex = at;
    field.dispatchEvent(new Event('change'));
    await settle();
  }

  beforeEach(() => {
    doubles = serviceDoubles();
    doubles.api.listResults.and.returnValue(of(SEASON));
    doubles.api.getResults.and.returnValue(of(DETAIL));
    TestBed.configureTestingModule({
      declarations: [ResultsSeasonComponent, ResultsDetailComponent, GapComponent, ...ANSWER_STUBS],
      imports: [FormsModule, InViewModule, PagerModule, RouterModule],
      providers: [
        ...doubles.providers,
        provideRouter([
          { path: 'results', component: ResultsSeasonComponent },
          { path: 'results/:document_id', component: ResultsDetailComponent },
          { path: 'reports/:document_id', children: [] },
        ]),
      ],
    });
  });

  it('offers no file after a failed load, and names the file after the list that is loaded', async () => {
    await open('/results');
    const link = document.createElement('a');
    spyOn(link, 'click');
    const make = document.createElement.bind(document);
    const file = spyOn(URL, 'createObjectURL').and.returnValue('blob:sample');
    spyOn(document, 'createElement').and.callFake((name: string) =>
      name === 'a' ? link : make(name),
    );
    await press('download');
    expect(link.download).toBe('results-2025-Q2.csv');
    expect(await (file.calls.mostRecent().args[0] as Blob).text()).toContain('"Q2 2025"');

    doubles.api.listResults.and.returnValue(throwError(() => new Error('down')));
    await chooseQuarter(1);
    expect(all('load-failed').length).toBe(1);
    expect(all('download').length).toBe(0);

    doubles.api.listResults.and.returnValue(of(SEASON));
    await chooseQuarter(0);
    expect(all('load-failed').length).toBe(0);
    expect(all('download').length).toBe(1);
  });

  it('keeps each choice in the address, and asks the server only for another list', async () => {
    await open('/results');
    expect(names()).toEqual(['ZZA', 'ZZB', 'ZZC']);
    await press('sort-eps');
    expect(names()).toEqual(['ZZB', 'ZZA', 'ZZC']);
    await press('sort-eps');
    expect(names()).toEqual(['ZZA', 'ZZB', 'ZZC']);
    expect(root().querySelector('[aria-sort]')?.getAttribute('aria-sort')).toBe('ascending');
    await press('tab-lowered');
    expect(all('tab-lowered')[0].getAttribute('aria-pressed')).toBe('true');
    const find = all('results-find')[0] as HTMLInputElement;
    find.value = 'zzc';
    find.dispatchEvent(new Event('input'));
    await settle();
    expect(names()).toEqual(['ZZC']);
    expect(address()).toBe(
      '/results?quarter=2025-Q2&filter=lowered&sort=eps-ascending&find=zzc',
    );
    expect(doubles.api.listResults).toHaveBeenCalledTimes(1);
  });

  it('shows 25 companies a page, keeps the page in the address, and starts a new list at 1', async () => {
    const rows = Array.from({ length: 30 }, (_, at) => row(`Z${String(at + 1).padStart(2, '0')}`, {}));
    doubles.api.listResults.and.returnValue(of({ ...SEASON, rows }));
    await open('/results');
    expect(names().length).toBe(25);
    await press('next-page');
    expect(names()).toEqual(['Z26', 'Z27', 'Z28', 'Z29', 'Z30']);
    expect(address()).toBe('/results?quarter=2025-Q2&page=2');
    await press('sort-eps');
    expect(names().length).toBe(25);
    expect(address()).not.toContain('page=');
  });

  it('opens at the page of the address, or at the last one', async () => {
    const rows = Array.from({ length: 30 }, (_, at) => row(`Z${at + 1}`, {}));
    doubles.api.listResults.and.returnValue(of({ ...SEASON, rows }));
    await open('/results?quarter=2025-Q2&page=9');
    expect(names().length).toBe(5);
    expect(all('page')[0].textContent).toBe('Page 2 of 2');
  });

  it('names five companies of a shared reason, and the rest on a press', async () => {
    const reasons = [{ driver: 'demand', effect: 'helped', text: 'A cause.' }] as never;
    const rows = ['A', 'B', 'C', 'D', 'E', 'F', 'G'].map((name) => row(name, { reasons }));
    doubles.api.listResults.and.returnValue(of({ ...SEASON, rows }));
    await open('/results');
    // A dash for the eye, and words for a screen reader.
    expect(all('results-row')[0].querySelector('.visually-hidden')!.textContent).toBe('Not stated');
    await press('tab-shared');
    expect(address()).toContain('list=shared');
    expect(all('results-row').length).toBe(0);
    const reason = () => all('shared-reason')[0].textContent!.replace(/\s+/g, ' ').trim();
    expect(reason()).toContain('7 companies: A, B, C, D, E 2 more');
    await press('more-names');
    expect(reason()).toContain('A, B, C, D, E, F, G Show fewer');
    expect(all('more-names')[0].getAttribute('aria-expanded')).toBe('true');
  });

  it('opens with the choices of the address', async () => {
    await open('/results?quarter=2025-Q2&filter=lowered&sort=eps-ascending&find=zza');
    expect(names()).toEqual(['ZZA']);
    expect((all('results-find')[0] as HTMLInputElement).value).toBe('zza');
  });

  it('leads back to the list with its choices, also after the report', async () => {
    const list = '/results?quarter=2025-Q2&sector=Energy';
    await open(list);
    root().querySelector<HTMLElement>('[data-testid="results-row"] a')?.click();
    await settle();
    expect(TestBed.inject(Location).getState()).toEqual(jasmine.objectContaining({ back: list }));
    expect(all('back')[0].getAttribute('href')).toBe(list);

    const result = address();
    await press('open-source');
    expect(TestBed.inject(Location).getState()).toEqual(
      jasmine.objectContaining({ back: result, highlight: 'Quote 1.' }),
    );
    await harness.navigateByUrl(result);
    await settle();
    expect(all('back')[0].getAttribute('href')).toBe(list);
  });

  it('takes no other address as the way back', async () => {
    await open('/results');
    await TestBed.inject(Router).navigateByUrl('/results/RPT-ZZA', {
      state: { back: 'https://example.com' },
    });
    await settle();
    expect(all('back')[0].getAttribute('href')).toBe('/results');
  });

  it('leads from "Figures disagree" to the words that explain it', async () => {
    const text = 'EPS: the two changes differ.';
    const rows = [row('ZZA', { disagrees: true })];
    doubles.api.listResults.and.returnValue(of({ ...SEASON, rows }));
    doubles.api.getResults.and.returnValue(of({ ...DETAIL, conflicts: [{ text, source: 1 }] }));
    await open('/results');
    const move = spyOn(window, 'scrollBy');
    root().style.paddingTop = '3000px';
    await press('disagree');
    expect(all('conflict')[0].textContent).toContain(text);
    expect(move).toHaveBeenCalled();
    root().style.paddingTop = '';
  });

  it('leads to a source under the figures and back to its number', async () => {
    await open('/results/RPT-ZZA');
    const screen = root().querySelector<HTMLElement>('.with-source')!;
    // A window of 1180, less the open side bar, the padding and a scroll bar.
    screen.style.width = '805px';
    await press('cite', 1);
    expect(all('results-quote')[0].textContent).toBe('Quote 2.');
    expect(all('to-figures').length).toBe(0);

    screen.style.width = '500px';
    await press('cite', 1);
    expect(document.activeElement).toBe(all('results-source')[0]);
    await press('to-figures');
    expect(document.activeElement).toBe(all('cite')[1]);
    expect(all('to-figures').length).toBe(0);
  });
});
