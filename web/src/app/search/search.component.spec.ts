import { HttpErrorResponse } from '@angular/common/http';
import { ComponentFixture, fakeAsync, TestBed, tick } from '@angular/core/testing';
import { FormsModule } from '@angular/forms';
import { MatAutocompleteModule } from '@angular/material/autocomplete';
import { By } from '@angular/platform-browser';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { RouterModule } from '@angular/router';
import { of, Subject, throwError } from 'rxjs';

import { Block, ReportFacets, ReportList, ReportListItem } from '../core/api.types';
import { InViewModule } from '../core/in-view.directive';
import { PagerModule } from '../core/pager.component';
import { SessionService } from '../core/session.service';
import { SuggestionsService } from '../core/suggestions.service';
import { ShownTurn, TurnRunnerService } from '../core/turn-runner.service';
import {
  FACETS,
  HIT,
  RAIL,
  RAIL_ITEM,
  RATES_ITEM,
  SENTENCE,
  TURN,
} from '../shared/report-viewer/sample-replies';
import {
  ANSWER_STUBS,
  page,
  serviceDoubles,
  StubMicComponent,
} from '../shared/report-viewer/testing';
import { SearchPlaceService } from './search-place.service';
import { SearchComponent } from './search.component';

describe('SearchComponent', () => {
  let doubles: ReturnType<typeof serviceDoubles>;
  let fixture: ComponentFixture<SearchComponent>;
  /** Who is signed in. The screen keeps its place for a user only. */
  let session: { state: { user: { user_key: string } } | null };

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
    localStorage.clear();
    doubles = serviceDoubles();
    doubles.api.getReportFacets.and.returnValue(of(FACETS));
    doubles.api.listReports.and.returnValue(of(listOf([RAIL_ITEM, RATES_ITEM])));
    session = { state: null };
    TestBed.configureTestingModule({
      declarations: [SearchComponent, ...ANSWER_STUBS],
      imports: [
        FormsModule,
        MatAutocompleteModule,
        NoopAnimationsModule,
        InViewModule,
        PagerModule,
        RouterModule.forRoot([]),
      ],
      providers: [...doubles.providers, { provide: SessionService, useValue: session }],
    });
  });

  // A test that turns the suggestions on does not leave them on for the suite that runs next.
  afterEach(() => localStorage.clear());

  it('By attributes: calls listReports with the company and the type, 20 a page', fakeAsync(() => {
    doubles.api.searchCompanies.and.returnValue(of({ items: [RAIL] }));
    open();
    expect(lastQuery()).toEqual({ page: 1, page_size: 20 });

    const company = page(fixture).all('filter-company')[0] as HTMLInputElement;
    company.dispatchEvent(new Event('focusin'));
    type(company, 'Sam');
    expect(doubles.api.searchCompanies).toHaveBeenCalledOnceWith('Sam', true);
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
      'Company report Target change',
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

  it('By attributes: a typed ticker is a choice, and any other text is not searched', fakeAsync(() => {
    doubles.api.searchCompanies.and.returnValue(of({ items: [RAIL] }));
    open();
    document.body.append(fixture.nativeElement);
    const company = page(fixture).all('filter-company')[0] as HTMLInputElement;
    for (const text of ['Sam', 'S']) {
      type(company, text);
      page(fixture).click('search');
      settle();
      expect(company.value).toBe(text);
      expect(page(fixture).text('company-problem')).toBe('Choose a company from the list.');
      expect(company.getAttribute('aria-invalid')).toBe('true');
      expect(company.getAttribute('aria-describedby')).toBe('company-problem');
      expect(document.activeElement).toBe(company);
      expect(doubles.api.listReports).toHaveBeenCalledTimes(1); // the list of the start only
    }

    type(company, ' zzrl ');
    expect(page(fixture).has('company-problem')).toBeFalse();
    page(fixture).click('search');
    settle();
    expect(company.value).toBe('Sample Rail Co.');
    expect(lastQuery()).toEqual({ company: 'ZZRL:XZZA', page: 1, page_size: 20 });
  }));

  it('By attributes: a ticker that cannot be looked up is not searched', fakeAsync(() => {
    doubles.api.searchCompanies.and.returnValue(throwError(() => new Error('Server text')));
    open();
    type(page(fixture).all('filter-company')[0] as HTMLInputElement, 'ZZRL');
    page(fixture).click('search');
    settle();
    expect(page(fixture).text('company-problem')).toBe(
      'The company could not be looked up. Try again.',
    );
    expect(doubles.api.listReports).toHaveBeenCalledTimes(1);
  }));

  it('By attributes: dates in the wrong order are not searched', fakeAsync(() => {
    open();
    const [from, to] = ['filter-from', 'filter-to'].map(
      (id) => page(fixture).all(id)[0] as HTMLInputElement,
    );
    type(from, '2025-09-26');
    type(to, '2025-09-01');
    page(fixture).click('search');
    settle();
    expect(page(fixture).text('dates-problem')).toBe('The start date is after the end date.');
    expect(from.getAttribute('aria-invalid')).toBe('true');
    expect(doubles.api.listReports).toHaveBeenCalledTimes(1);

    type(to, '2025-09-26'); // one day is a period
    expect(page(fixture).has('dates-problem')).toBeFalse();
    page(fixture).click('search');
    settle();
    expect(lastQuery()).toEqual({
      published_from: '2025-09-26',
      published_to: '2025-09-26',
      page: 1,
      page_size: 20,
    });
  }));

  it('"Clear filters": empties the fields and shows every report', fakeAsync(() => {
    open();
    const clear = () => page(fixture).all('clear-filters')[0];
    expect(clear().getAttribute('aria-disabled')).toBe('true');
    page(fixture).click('clear-filters');
    expect(doubles.api.listReports).toHaveBeenCalledTimes(1);

    type(page(fixture).all('filter-company')[0] as HTMLInputElement, 'Sam');
    choose('filter-type', 'Company report');
    settle();
    expect(clear().getAttribute('aria-disabled')).toBe('false');
    page(fixture).click('clear-filters');
    settle();
    settle(); // `ngModel` writes the emptied fields one turn later
    expect((page(fixture).all('filter-company')[0] as HTMLInputElement).value).toBe('');
    const select = page(fixture).all('filter-type')[0] as HTMLSelectElement;
    expect(select.selectedOptions[0].text).toBe('All types');
    expect(lastQuery()).toEqual({ page: 1, page_size: 20 });
    expect(clear().getAttribute('aria-disabled')).toBe('true');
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

  it('By attributes: a part of the title or of the file name', fakeAsync(() => {
    open();
    type(page(fixture).all('filter-name')[0] as HTMLInputElement, 'RPT000124.pdf');
    choose('filter-reason', 'Target change');
    choose('filter-industry', 'Railways');
    page(fixture).click('search');
    settle();
    expect(lastQuery()).toEqual({
      name: 'RPT000124.pdf',
      report_reason: 'Target change',
      industry: 'Railways',
      page: 1,
      page_size: 20,
    });
    expect(options('filter-reason')).toEqual(['All reasons', 'Earnings update', 'Target change']);
  }));

  it('By attributes: the subject, the frequency and the series', fakeAsync(() => {
    open();
    choose('filter-subject', 'Fund');
    choose('filter-frequency', 'Monthly');
    choose('filter-series', 'Morning Note');
    page(fixture).click('search');
    settle();
    expect(lastQuery()).toEqual({
      subject: 'Fund',
      frequency: 'Monthly',
      series: 'Morning Note',
      page: 1,
      page_size: 20,
    });
    expect(options('filter-subject')).toEqual(['All subjects', 'Company', 'Fund']);
  }));

  it('A store with no report reason: no empty list', fakeAsync(() => {
    doubles.api.getReportFacets.and.returnValue(
      of({
        ...FACETS,
        report_reasons: [],
        industries: [],
        subjects: [],
        frequencies: [],
        series: [],
      }),
    );
    open();
    for (const name of ['subject', 'frequency', 'series']) {
      expect(page(fixture).has(`filter-${name}`)).toBeFalse();
    }
    expect(page(fixture).has('filter-reason')).toBeFalse();
    expect(page(fixture).has('filter-industry')).toBeFalse();
    expect(page(fixture).has('filter-name')).toBeTrue();
  }));

  it('Recent topics: kept, offered and cleared', fakeAsync(() => {
    doubles.runner.run.and.returnValue(of({ ...TURN, origin: 'search', blocks: [] }));
    open();
    expect(page(fixture).has('clear-recent')).toBeFalse();
    findTopic('grain volume risk');
    findTopic('wage talks');
    findTopic('Grain volume risk');
    // The newest first, and a topic once, however it is written.
    expect(fixture.componentInstance.recent).toEqual(['Grain volume risk', 'wage talks']);

    // Another visit of the same user: the browser kept the list.
    open();
    const topic = page(fixture).all('topic')[0] as HTMLInputElement;
    topic.dispatchEvent(new Event('focusin'));
    type(topic, 'wage');
    const offered = () =>
      Array.from(document.querySelectorAll<HTMLElement>('mat-option')).map((option) =>
        option.textContent!.trim(),
      );
    expect(offered()).toEqual(['wage talks', 'Clear recent searches']);
    doubles.runner.run.calls.reset();
    document.querySelector<HTMLElement>('mat-option')!.click();
    settle();
    // A recent topic that the user takes is searched at once.
    expect(doubles.runner.run).toHaveBeenCalledOnceWith({
      origin: 'search',
      action: 'topic_search',
      question: 'wage talks',
      suggestions: false,
    });

    type(topic, 'wage');
    doubles.runner.run.calls.reset();
    document.querySelector<HTMLElement>('#clear-recent')!.click();
    settle();
    expect(doubles.runner.run).not.toHaveBeenCalled();
    expect(fixture.componentInstance.recent).toEqual([]);
    open();
    expect(page(fixture).has('clear-recent')).toBeFalse();
  }));

  it('Recent topics: the browser keeps eight', fakeAsync(() => {
    doubles.runner.run.and.returnValue(of({ ...TURN, origin: 'search', blocks: [] }));
    open();
    for (let number = 1; number <= 10; number += 1) findTopic(`topic ${number}`);
    expect(fixture.componentInstance.recent.length).toBe(8);
    expect(fixture.componentInstance.recent[0]).toBe('topic 10');
  }));

  it('The microphone: the spoken topic fills the field and is not searched', fakeAsync(() => {
    open();
    const mic = fixture.debugElement.query(By.directive(StubMicComponent));
    (mic.componentInstance as StubMicComponent).heard.emit('grain volume risk');
    settle();
    expect((page(fixture).all('topic')[0] as HTMLInputElement).value).toBe('grain volume risk');
    expect(doubles.runner.run).not.toHaveBeenCalled();
  }));

  it('A user with one research area: the filter offers it only', fakeAsync(() => {
    doubles.api.getReportFacets.and.returnValue(of({ ...FACETS, research_areas: ['equity'] }));
    open();
    expect(options('filter-area')).toEqual(['All areas', 'Equity']);
  }));

  it('Many topic results: 10 a page, and a new search starts at the first page', fakeAsync(() => {
    const hits = Array.from({ length: 12 }, (_, index) => ({
      ...HIT,
      seq: index + 1,
      report_hit: { ...HIT.report_hit!, title: `Report ${index + 1}` },
    }));
    doubles.runner.run.and.returnValue(of({ ...TURN, origin: 'search', blocks: hits }));
    open();
    findTopic('grain volume risk');
    settle();
    const topic = () => page(fixture).all('by-topic')[0];
    const titles = () => [...topic().querySelectorAll('.hit-title')].map((a) => a.textContent);
    const pager = (id: string) => topic().querySelector<HTMLElement>(`[data-testid="${id}"]`)!;
    expect(titles().length).toBe(10);
    expect(pager('page').textContent).toBe('Page 1 of 2');
    pager('next-page').click();
    settle();
    expect(titles()).toEqual(['Report 11', 'Report 12']);
    findTopic('wage talks');
    settle();
    expect(pager('page').textContent).toBe('Page 1 of 2');
    expect(titles()[0]).toBe('Report 1');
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
      suggestions: false,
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
    choose('filter-area', 'Equity');
    type(page(fixture).all('filter-from')[0] as HTMLInputElement, '2025-09-26');
    page(fixture).click('search');
    settle();
    expect(page(fixture).text('count')).toBe(
      'No report matches. Filters in use: report type Rates note, research area Equity, ' +
        'published from 26 Sep 2025.',
    );
    expect(page(fixture).has('reports')).toBeFalse();
    const select = page(fixture).all('filter-type')[0] as HTMLSelectElement;
    expect(select.selectedOptions[0].text).toBe('Rates note');
    page(fixture).click('clear-filters-empty');
    settle();
    expect(lastQuery()).toEqual({ page: 1, page_size: 20 });
    expect(page(fixture).text('count')).toBe('No report matches.');
    expect(page(fixture).has('clear-filters-empty')).toBeFalse();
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
    expect(page(fixture).text('topic-empty')).toBe(
      'No report matches. Try other words, or a wider topic.',
    );
    expect((page(fixture).all('topic')[0] as HTMLInputElement).value).toBe('tea');
    expect(page(fixture).text('by-topic')).not.toContain('Passages that score');
  }));

  it('The reports of a topic cannot be ranked', fakeAsync(() => {
    // What the server sends when the ranker gives no score: its notice, then passages.
    const notice: Block = {
      ...SENTENCE,
      kind: 'notice',
      text: 'The assistant cannot write an answer at the moment. These passages match.',
      citations: [],
      view: null,
      notice_kind: 'passage_only',
    };
    const passage: Block = { ...SENTENCE, seq: 2, kind: 'passage' };
    const older: Block = { ...notice, text: 'Older than a year.', notice_kind: 'older_evidence' };
    doubles.runner.run.and.returnValues(
      of({ ...TURN, origin: 'search', blocks: [notice, passage] }),
      of({ ...TURN, origin: 'search', blocks: [older, { ...HIT, seq: 2 }] }),
    );
    open();
    findTopic('rail');
    expect(page(fixture).text('topic-unranked')).toBe(
      'The search cannot rank the reports at the moment. Try again later.',
    );
    // This screen draws no passage: it does not speak of passages, and reports do match.
    expect(page(fixture).has('topic-notice')).toBeFalse();
    expect(page(fixture).has('topic-empty')).toBeFalse();
    expect(page(fixture).has('report-hit')).toBeFalse();
    // Any other notice of the server is shown, with the reports.
    findTopic('rail');
    expect(page(fixture).text('topic-notice')).toBe('Older than a year.');
    expect(page(fixture).has('topic-unranked')).toBeFalse();
    expect(page(fixture).all('report-hit').length).toBe(1);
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

  it('A summary asks for no follow-up: a topic search asks for none either', fakeAsync(() => {
    TestBed.overrideProvider(SuggestionsService, { useValue: { on: true } });
    // The runner itself: with the suggestions on, it sends a request as the screen made it.
    TestBed.overrideProvider(TurnRunnerService, { useFactory: () => new TurnRunnerService() });
    open();
    findTopic('grain volume risk');
    expect(doubles.api.createTurn).toHaveBeenCalledOnceWith({
      origin: 'search',
      action: 'topic_search',
      question: 'grain volume risk',
      suggestions: false,
    });
  }));

  describe('with a user who comes back to the screen', () => {
    const TOPIC = 'grain volume risk';
    const hits = Array.from({ length: 12 }, (_, index) => ({
      ...HIT,
      seq: index + 1,
      report_hit: { ...HIT.report_hit!, title: `Report ${index + 1}` },
    }));
    const FOUND: ShownTurn = {
      ...TURN,
      origin: 'search',
      action: 'topic_search',
      question: TOPIC,
      scope: null,
      blocks: hits,
    };
    const field = (id: string) => page(fixture).all(id)[0] as HTMLInputElement;
    const chosen = (id: string) =>
      (page(fixture).all(id)[0] as HTMLSelectElement).selectedOptions[0].text;
    const topicPart = () => page(fixture).all('by-topic')[0];
    const titles = () => [...topicPart().querySelectorAll('.hit-title')].map((a) => a.textContent);
    const pages = () => doubles.api.listReports.calls.allArgs().map(([query]) => query?.page);

    /** The user opens a report, or another screen: this screen is closed. */
    function leave(): void {
      fixture.destroy();
      doubles.api.listReports.calls.reset();
      doubles.runner.run.calls.reset();
    }

    beforeEach(() => {
      session.state = { user: { user_key: 'u_one' } };
      doubles.api.listReports.and.callFake((query) => of(listOf([RAIL_ITEM], 41, query?.page)));
      doubles.runner.run.and.returnValue(of(FOUND));
    });

    it('Back to the report search: the filters, the page and the topic results are as they were', fakeAsync(() => {
      doubles.api.searchCompanies.and.returnValue(of({ items: [RAIL] }));
      open();
      field('filter-company').dispatchEvent(new Event('focusin'));
      type(field('filter-company'), 'Sam');
      document.querySelector<HTMLElement>('mat-option')!.click();
      settle();
      choose('filter-sector', 'Transportation');
      page(fixture).click('search');
      choose('filter-region', 'Region A'); // not searched: the field keeps it, the list does not
      page(fixture).click('next-page');
      findTopic(TOPIC);
      topicPart().querySelector<HTMLElement>('[data-testid="next-page"]')!.click();
      settle();
      expect(titles()).toEqual(['Report 11', 'Report 12']);

      leave();
      doubles.api.getTurn.and.returnValue(of(FOUND));
      open();

      // The rows are read again, with the filters and the page of the list that was shown.
      expect(doubles.api.listReports).toHaveBeenCalledOnceWith({
        company: 'ZZRL:XZZA',
        sector: 'Transportation',
        page: 2,
        page_size: 20,
      });
      const list = page(fixture).all('by-attributes')[0];
      expect(list.querySelector('[data-testid="page"]')!.textContent).toBe('Page 2 of 3');
      expect(field('filter-company').value).toBe('Sample Rail Co.');
      expect(chosen('filter-sector')).toBe('Transportation');
      expect(chosen('filter-region')).toBe('Region A');
      const more = page(fixture).all('more-filters')[0];
      expect(more.getAttribute('aria-expanded')).withContext('a filter in use is in view').toBe('true');
      // The topic search is read again by its number: no turn is sent, and no model runs.
      expect(doubles.api.getTurn).toHaveBeenCalledOnceWith(TURN.turn_id);
      expect(doubles.runner.run).not.toHaveBeenCalled();
      expect(field('topic').value).toBe(TOPIC);
      expect(titles()).toEqual(['Report 11', 'Report 12']);
      expect(page(fixture).has('topic-busy')).toBeFalse();
    }));

    it('Back to the report search: what the user chose is kept, and no row, hit or answer', fakeAsync(() => {
      open();
      choose('filter-sector', 'Transportation');
      page(fixture).click('search');
      findTopic(TOPIC);
      expect(page(fixture).all('report-row').length).toBe(1);
      expect(titles().length).toBe(10);
      leave();
      expect(TestBed.inject(SearchPlaceService).take('u_one')).toEqual({
        filters: { sector: 'Transportation' },
        company: null,
        applied: { sector: 'Transportation' },
        inUse: 'Filters in use: sector Transportation.',
        page: 1,
        turnId: TURN.turn_id,
        hitPage: 1,
      });
    }));

    it('Back to the report search: the filters show at once, and their values are read again', fakeAsync(() => {
      open();
      leave();
      doubles.loader.start.calls.reset();
      const facets = new Subject<ReportFacets>();
      doubles.api.getReportFacets.and.returnValue(facets);
      open();
      expect(doubles.loader.start).not.toHaveBeenCalled();
      expect(options('filter-sector')).toContain('Transportation');
      expect(page(fixture).has('report-row')).toBeFalse(); // no row of the last visit

      facets.next({ ...FACETS, sectors: ['Utilities'] });
      facets.complete();
      settle();
      expect(options('filter-sector')).toEqual(['All sectors', 'Utilities']);
      expect(page(fixture).has('report-row')).toBeTrue();
    }));

    it('Back to the report search: a page after the end of a list that got shorter', fakeAsync(() => {
      let total = 41;
      doubles.api.listReports.and.callFake((query) => {
        const here = (query?.page ?? 1) <= Math.ceil(total / 20);
        return of(listOf(here ? [RAIL_ITEM] : [], total, query?.page));
      });
      open();
      page(fixture).click('next-page');
      page(fixture).click('next-page');
      expect(page(fixture).text('page')).toBe('Page 3 of 3');

      leave();
      total = 21; // reports were withdrawn meanwhile
      open();
      // The page that was kept holds no row now: the last page shows, and its buttons work.
      expect(pages()).toEqual([3, 2]);
      expect(page(fixture).text('page')).toBe('Page 2 of 2');
      expect(page(fixture).all('report-row').length).toBe(1);
      expect(page(fixture).text('count')).toBe('21 reports, newest first');
      page(fixture).click('previous-page');
      expect(page(fixture).text('page')).toBe('Page 1 of 2');
    }));

    it('Back to the report search: a topic search that is gone shows the start state', fakeAsync(() => {
      open();
      findTopic(TOPIC);
      leave();
      doubles.api.getTurn.and.returnValue(throwError(() => new HttpErrorResponse({ status: 404 })));
      open();
      expect(doubles.api.getTurn).toHaveBeenCalledOnceWith(TURN.turn_id);
      const parts = ['topic-busy', 'topic-failed', 'topic-refused', 'topic-empty', 'report-hit'];
      for (const id of parts) expect(page(fixture).has(id)).withContext(id).toBeFalse();
      expect(field('topic').value).toBe('');
      expect(page(fixture).has('load-failed')).toBeFalse();
      expect(page(fixture).all('report-row').length).toBe(1);
      // The next way back asks for no turn.
      leave();
      doubles.api.getTurn.calls.reset();
      open();
      expect(doubles.api.getTurn).not.toHaveBeenCalled();
    }));

    it('Back to the report search: a topic search that was not read yet is asked for at the next return', fakeAsync(() => {
      open();
      findTopic(TOPIC);
      topicPart().querySelector<HTMLElement>('[data-testid="next-page"]')!.click();
      settle();
      leave();
      // The user comes back, and leaves again before the topic search was read.
      const reply = new Subject<ShownTurn>();
      doubles.api.getTurn.and.returnValue(reply);
      open();
      expect(page(fixture).has('topic-busy')).toBeTrue();
      leave();
      expect(reply.observed).toBeFalse();
      doubles.api.getTurn.calls.reset();
      doubles.api.getTurn.and.returnValue(of(FOUND));
      open();
      expect(doubles.api.getTurn).toHaveBeenCalledOnceWith(TURN.turn_id);
      expect(field('topic').value).toBe(TOPIC);
      expect(titles()).toEqual(['Report 11', 'Report 12']);
      // The turn was read: from here the page of its results is the one that the user sees.
      topicPart().querySelector<HTMLElement>('[data-testid="previous-page"]')!.click();
      settle();
      leave();
      expect(TestBed.inject(SearchPlaceService).take('u_one')?.hitPage).toBe(1);
    }));

    it('Back to the report search: a topic search that could not be read is asked for again', fakeAsync(() => {
      open();
      findTopic(TOPIC);
      leave();
      // The session ended, the server failed, the network failed: the turn may still be there.
      for (const status of [401, 500, 0]) {
        doubles.api.getTurn.calls.reset();
        doubles.api.getTurn.and.returnValue(throwError(() => new HttpErrorResponse({ status })));
        open();
        expect(doubles.api.getTurn).withContext(String(status)).toHaveBeenCalledOnceWith(TURN.turn_id);
        expect(titles()).toEqual([]);
        leave();
      }
      doubles.api.getTurn.calls.reset();
      doubles.api.getTurn.and.returnValue(of(FOUND));
      open();
      expect(doubles.api.getTurn).toHaveBeenCalledOnceWith(TURN.turn_id);
      expect(titles().length).toBe(10);
      // A new topic search takes the place of one that could not be read: its page is kept.
      leave();
      doubles.api.getTurn.and.returnValue(throwError(() => new HttpErrorResponse({ status: 500 })));
      open();
      findTopic(TOPIC);
      topicPart().querySelector<HTMLElement>('[data-testid="next-page"]')!.click();
      settle();
      leave();
      expect(TestBed.inject(SearchPlaceService).take('u_one')?.hitPage).toBe(2);
    }));

    it('Back to the report search: a topic search that still runs goes on to its end', fakeAsync(() => {
      const running: ShownTurn = { ...FOUND, status: 'running', blocks: [] };
      const sent = new Subject<ShownTurn>();
      doubles.runner.run.and.returnValue(sent);
      open();
      findTopic(TOPIC);
      sent.next(running); // the server took the turn, and the user leaves before its end
      leave();

      const followed = new Subject<ShownTurn>();
      doubles.api.getTurn.and.returnValue(of(running));
      doubles.runner.follow.and.returnValue(followed);
      open();
      expect(sent.observed).toBeFalse();
      expect(doubles.runner.follow).toHaveBeenCalledOnceWith(running);
      expect(field('topic').value).toBe(TOPIC);
      expect(page(fixture).has('topic-busy')).toBeTrue();
      expect(page(fixture).has('topic-empty')).toBeFalse();

      followed.next({ ...FOUND, blocks: [HIT] });
      followed.complete();
      settle();
      expect(page(fixture).all('report-hit').length).toBe(1);
      expect(page(fixture).has('topic-busy')).toBeFalse();
      expect(doubles.runner.run).not.toHaveBeenCalled();
    }));

    it('Back to the report search: another user of the same page finds an empty screen', fakeAsync(() => {
      open();
      choose('filter-sector', 'Transportation');
      page(fixture).click('search');
      findTopic(TOPIC);
      leave();

      session.state = { user: { user_key: 'u_two' } }; // the first user signed out
      open();
      expect(doubles.api.listReports).toHaveBeenCalledOnceWith({ page: 1, page_size: 20 });
      expect(chosen('filter-sector')).toBe('All sectors');
      expect(doubles.api.getTurn).not.toHaveBeenCalled();
      expect(field('topic').value).toBe('');
      expect(titles()).toEqual([]);
    }));
  });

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
