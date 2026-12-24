import { ComponentFixture, fakeAsync, TestBed, tick } from '@angular/core/testing';
import { FormsModule } from '@angular/forms';
import { MatAutocompleteModule } from '@angular/material/autocomplete';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { RouterModule } from '@angular/router';
import { of, Subject, throwError } from 'rxjs';

import { ReportList, ReportListItem } from '../core/api.types';
import {
  FACETS,
  HIT,
  RAIL,
  RAIL_ITEM,
  RATES_ITEM,
  TURN,
} from '../shared/report-viewer/sample-replies';
import { ANSWER_STUBS, page, serviceDoubles } from '../shared/report-viewer/testing';
import { SearchComponent } from './search.component';

describe('SearchComponent', () => {
  let doubles: ReturnType<typeof serviceDoubles>;
  let fixture: ComponentFixture<SearchComponent>;

  const listOf = (items: ReportListItem[], total = items.length, number = 1): ReportList => ({
    total,
    page: number,
    page_size: 20,
    items,
  });
  const lastQuery = () => doubles.api.listReports.calls.mostRecent().args[0];

  function open(): void {
    fixture = TestBed.createComponent(SearchComponent);
    settle();
  }

  /** Runs what `ngModel` puts off. */
  function settle(): void {
    fixture.detectChanges();
    tick(300);
    fixture.detectChanges();
  }

  function choose(id: string, label: string): void {
    const select = page(fixture).all(id)[0] as HTMLSelectElement;
    select.selectedIndex = Array.from(select.options).findIndex((option) => option.text === label);
    select.dispatchEvent(new Event('change'));
  }

  function type(input: HTMLInputElement, text: string): void {
    input.value = text;
    input.dispatchEvent(new Event('input'));
    settle();
  }

  const options = (id: string) =>
    Array.from((page(fixture).all(id)[0] as HTMLSelectElement).options).map((option) => option.text);

  function findTopic(topic: string): void {
    type(page(fixture).all('topic')[0] as HTMLInputElement, topic);
    page(fixture).click('search-topic');
    settle();
  }

  beforeEach(() => {
    doubles = serviceDoubles();
    doubles.api.getReportFacets.and.returnValue(of(FACETS));
    doubles.api.listReports.and.returnValue(of(listOf([RAIL_ITEM, RATES_ITEM])));
    TestBed.configureTestingModule({
      declarations: [SearchComponent, ...ANSWER_STUBS],
      imports: [FormsModule, MatAutocompleteModule, NoopAnimationsModule, RouterModule.forRoot([])],
      providers: doubles.providers,
    });
  });

  it('By attributes: calls listReports with the company and the type, 20 a page', fakeAsync(() => {
    doubles.api.searchCompanies.and.returnValue(of({ items: [RAIL] }));
    open();
    expect(lastQuery()).toEqual({ page: 1, page_size: 20 });

    const company = page(fixture).all('filter-company')[0] as HTMLInputElement;
    company.dispatchEvent(new Event('focusin'));
    type(company, 'Sam');
    expect(doubles.api.searchCompanies).toHaveBeenCalledOnceWith('Sam');
    document.querySelector<HTMLElement>('mat-option')!.click();
    settle();
    expect(company.value).toBe('Sample Rail Co.');
    choose('filter-type', 'Company report');
    page(fixture).click('search');
    settle();
    expect(lastQuery()).toEqual({
      company: 'ZZRL:XZZA',
      doc_kind: 'Company report',
      page: 1,
      page_size: 20,
    });

    const rows = page(fixture).all('report-row');
    expect(page(fixture).cells(rows[0])).toEqual([
      '26 Sep 2025',
      'ZZRL: Target raised after the September traffic data',
      'Sample Rail Co.',
      'Company report',
      '3',
    ]);
    expect(rows[0].querySelector('a')!.getAttribute('href')).toContain('/reports/RPT000124');
    expect(page(fixture).text('count')).toBe('2 reports, newest first');
  }));

  it('By attributes: the Search button and the count line show the wait for the list', fakeAsync(() => {
    open();
    const list = new Subject<ReportList>();
    doubles.api.listReports.and.returnValue(list);
    page(fixture).click('search');
    settle();
    const button = page(fixture).all('search')[0];
    const count = page(fixture).all('count')[0];
    expect(button.getAttribute('aria-busy')).toBe('true');
    expect(count.classList).toContain('aia-wait');
    expect(page(fixture).text('count')).toBe('Loading…');

    list.next(listOf([RAIL_ITEM]));
    list.complete();
    settle();
    expect(button.getAttribute('aria-busy')).toBe('false');
    expect(count.classList).not.toContain('aia-wait');
    expect(page(fixture).text('count')).toBe('1 report');
  }));

  it('By attributes: a company text that is not chosen from the list does not stay', fakeAsync(() => {
    open();
    const company = page(fixture).all('filter-company')[0] as HTMLInputElement;
    type(company, 'Sam');
    page(fixture).click('search');
    settle();
    expect(company.value).toBe('');
    expect(lastQuery()).toEqual({ page: 1, page_size: 20 });
  }));

  it('By attributes: the page buttons keep the filters of the list that is shown', fakeAsync(() => {
    doubles.api.listReports.and.callFake((query) =>
      of(listOf([RAIL_ITEM], 41, query?.page)),
    );
    open();
    choose('filter-sector', 'Transportation');
    page(fixture).click('search');
    choose('filter-region', 'Region A'); // not searched yet
    expect(page(fixture).text('page')).toBe('Page 1 of 3');
    page(fixture).click('next-page');
    expect(lastQuery()).toEqual({ sector: 'Transportation', page: 2, page_size: 20 });
    expect(page(fixture).text('page')).toBe('Page 2 of 3');
  }));

  it('Only FICC reports: the filter is sent, and the column for the company is empty', fakeAsync(() => {
    open();
    expect(options('filter-area')).toEqual(['All areas', 'Economics', 'Equity', 'FICC']);
    doubles.api.listReports.and.returnValue(of(listOf([RATES_ITEM])));
    choose('filter-area', 'FICC');
    page(fixture).click('search');
    expect(lastQuery()?.research_area).toBe('ficc');
    const rows = page(fixture).all('report-row');
    expect(rows.length).toBe(1);
    expect(page(fixture).cells(rows[0])[2]).toBe('');
  }));

  it('A user with one research area: the filter offers it only', fakeAsync(() => {
    doubles.api.getReportFacets.and.returnValue(of({ ...FACETS, research_areas: ['equity'] }));
    open();
    expect(options('filter-area')).toEqual(['All areas', 'Equity']);
  }));

  it('By topic: each hit is a result with its snippet, its mark and its relevance', fakeAsync(() => {
    const states = new Subject<typeof TURN>();
    doubles.runner.run.and.returnValue(states);
    open();
    findTopic('grain volume risk');
    expect(doubles.runner.run).toHaveBeenCalledOnceWith({
      origin: 'search',
      action: 'topic_search',
      question: 'grain volume risk',
    });
    expect(page(fixture).has('topic-busy')).toBeTrue();
    expect(page(fixture).has('topic-empty')).toBeFalse();
    states.next({ ...TURN, origin: 'search', blocks: [HIT] });
    states.complete();
    settle();

    expect(page(fixture).all('report-hit').length).toBe(1);
    expect(page(fixture).text('snippet')).toBe(
      'The main risks to our target are a grain harvest below the five-year average, the wage talks of early 2026.',
    );
    expect(page(fixture).all('snippet')[0].querySelector('mark')!.textContent).toBe(
      'a grain harvest below the five-year average',
    );
    expect(page(fixture).text('relevance')).toContain('3.6 of 4');
    const link = page(fixture).all('report-hit')[0].querySelector('a')!;
    expect(link.getAttribute('href')).toContain('/reports/RPT000123?page=3');
    expect(page(fixture).text('by-topic')).toContain(
      'Passages that score below 2.0 of 4 are not shown.',
    );
  }));

  it('No result: by attributes, and the filters stay', fakeAsync(() => {
    open();
    doubles.api.listReports.and.returnValue(of(listOf([])));
    choose('filter-type', 'Rates note');
    page(fixture).click('search');
    settle();
    expect(page(fixture).text('count')).toBe('No report matches.');
    expect(page(fixture).has('reports')).toBeFalse();
    const select = page(fixture).all('filter-type')[0] as HTMLSelectElement;
    expect(select.selectedOptions[0].text).toBe('Rates note');
  }));

  it('No result: by topic', fakeAsync(() => {
    doubles.runner.run.and.returnValue(
      of({
        ...TURN,
        status: 'declined',
        blocks: [],
        decline: { reason: 'no_evidence', text: 'No answer in the reports.', offer: null },
      }),
    );
    open();
    findTopic('tea');
    expect(page(fixture).text('topic-empty')).toBe('No report matches.');
    expect((page(fixture).all('topic')[0] as HTMLInputElement).value).toBe('tea');
    expect(page(fixture).text('by-topic')).not.toContain('Passages that score');
  }));

  it('shows the reason of any other decline, and a turn that failed', fakeAsync(() => {
    const decline = { reason: 'restricted' as const, text: 'Restricted: ZZBK.', offer: null };
    doubles.runner.run.and.returnValues(
      of({ ...TURN, status: 'declined', blocks: [], decline }),
      of({ ...TURN, status: 'failed', blocks: [] }),
    );
    open();
    findTopic('banks');
    expect(page(fixture).text('topic-declined')).toBe('Restricted: ZZBK.');
    findTopic('banks');
    expect(page(fixture).text('topic-failed')).toBe('The assistant cannot answer at the moment.');
  }));

  it('A call fails: a fixed text and a retry', fakeAsync(() => {
    doubles.api.listReports.and.returnValue(throwError(() => new Error('Server text')));
    open();
    expect(page(fixture).text('load-failed')).toContain('This could not be loaded.');
    expect(page(fixture).everything()).not.toContain('Server text');
    doubles.api.listReports.and.returnValue(of(listOf([RAIL_ITEM])));
    page(fixture).all('load-failed')[0].querySelector('button')!.click();
    settle();
    expect(page(fixture).all('report-row').length).toBe(1);
  }));
});
