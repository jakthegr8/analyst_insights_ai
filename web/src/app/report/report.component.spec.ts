import { Location } from '@angular/common';
import { HttpErrorResponse } from '@angular/common/http';
import { Component, EventEmitter, Input, NO_ERRORS_SCHEMA, Output, Type } from '@angular/core';
import { ComponentFixture, fakeAsync, TestBed, tick } from '@angular/core/testing';
import { By } from '@angular/platform-browser';
import { ActivatedRoute, convertToParamMap, Router, RouterModule } from '@angular/router';
import { NgxExtendedPdfViewerService } from 'ngx-extended-pdf-viewer';
import { BehaviorSubject, of, Subject, throwError } from 'rxjs';

import {
  ApiErrorCode,
  Conversation,
  ConversationList,
  ConversationSummary,
  ReportDetail,
  StarterList,
} from '../core/api.types';
import { ConversationListService } from '../core/conversation-list.service';
import { InViewDirective, InViewModule } from '../core/in-view.directive';
import { SessionService } from '../core/session.service';
import { ShownTurn, TurnRunnerService } from '../core/turn-runner.service';
import { ViewService } from '../core/view.service';
import { ReportViewerComponent, StartedFile } from '../shared/report-viewer/report-viewer.component';
import { PIPELINES, REPORT, SESSION, SOURCE, TURN } from '../shared/report-viewer/sample-replies';
import {
  ANSWER_STUBS,
  page,
  serviceDoubles,
  StubAskBoxComponent,
  StubReadAloudComponent,
  StubSourcesComponent,
  StubTurnComponent,
} from '../shared/report-viewer/testing';
import { ReportComponent } from './report.component';

@Component({
  selector: 'aia-report-viewer',
  standalone: false,
  template: '<ng-content></ng-content>',
})
class StubViewerComponent {
  @Input() document_id = '';
  @Input() page = 1;
  @Input() highlight: string | null = null;
  @Input() startedFile: StartedFile | null = null;
  @Output() readonly pageChange = new EventEmitter<number>();
  marks = 0;
  mark(): void {
    this.marks += 1;
  }
}

const PDF = new Blob(['%PDF'], { type: 'application/pdf' });

describe('ReportComponent', () => {
  let doubles: ReturnType<typeof serviceDoubles>;
  let fixture: ComponentFixture<ReportComponent>;
  let path: BehaviorSubject<ReturnType<typeof convertToParamMap>>;
  let query: BehaviorSubject<ReturnType<typeof convertToParamMap>>;

  const part = <T>(type: Type<T>) =>
    fixture.debugElement.query(By.directive(type))?.componentInstance as T;
  const viewer = () => part(StubViewerComponent);
  const refuse = (status: number, code: ApiErrorCode) =>
    throwError(
      () => new HttpErrorResponse({ status, error: { error: { code, message: 'Server text' } } }),
    );

  function open(report: Partial<ReportDetail> = {}): void {
    doubles.api.getReport.and.returnValue(of({ ...REPORT, ...report }));
    show();
  }

  function show(): void {
    fixture = TestBed.createComponent(ReportComponent);
    fixture.detectChanges();
  }

  beforeEach(() => {
    doubles = serviceDoubles();
    doubles.runner.run.and.returnValue(of(TURN));
    path = new BehaviorSubject(convertToParamMap({ document_id: 'RPT000123' }));
    query = new BehaviorSubject(convertToParamMap({}));
    TestBed.configureTestingModule({
      declarations: [ReportComponent, StubViewerComponent, ...ANSWER_STUBS],
      imports: [InViewModule, RouterModule.forRoot([])],
      providers: [
        ...doubles.providers,
        { provide: ActivatedRoute, useValue: { paramMap: path, queryParamMap: query } },
      ],
    });
  });

  it('shows the header, with the date in UTC', () => {
    open();
    const header = page(fixture).text('report-header');
    expect(header).toContain('ZZRL: Volume recovery supports a higher multiple');
    expect(header).toContain('Sample Rail Co. (ZZRL)');
    expect(header).toContain('25 Sep 2025');
    expect(header).toContain('5 pages');
    expect(header).toContain('Analyst A');
    expect(page(fixture).has('newer-report')).toBeFalse();
    expect(document.title)
      .withContext('the tab of the browser')
      .toBe('ZZRL: Volume recovery supports a higher multiple · Analyst Insights AI');
  });

  it('The tags of a report: its reason, its industry and the other companies that it names', () => {
    open({ mentioned_companies: [PIPELINES] });
    expect(page(fixture).text('report-reason')).toBe('Earnings update');
    expect(page(fixture).text('report-industry')).toBe('Railways');
    // A screen reader hears what each tag is.
    const header = page(fixture).text('report-header');
    for (const name of ['Industry: Railways', 'Report reason: Earnings update', 'Analyst: Analyst A']) {
      expect(header.replace(/\s+/g, ' ')).toContain(name);
    }
    const mentions = page(fixture).all('report-mentions')[0];
    expect(page(fixture).cells(mentions)).toEqual(['Also names', 'Sample Pipelines Co. (ZZPL)']);
  });

  it('A report with no reason: the header shows none, and no empty line of companies', () => {
    open({ report_reason: null, industry: null });
    for (const id of ['report-reason', 'report-industry', 'report-mentions']) {
      expect(page(fixture).has(id)).toBeFalse();
    }
  });

  it('What the first pages state: the headline, a company that is on no list, and the series', () => {
    open({
      headline: 'A strong quarter',
      company: null,
      stated_company: 'Sample Quarry Inc. (ZZQQ)',
      subject: 'Fund',
      frequency: 'Monthly',
      series: 'Morning Note',
      key_facts: [{ name: 'previous_rating', value: 'Hold', page: 1 }],
    });
    const texts = {
      'report-headline': 'A strong quarter',
      'stated-company': 'Sample Quarry Inc. (ZZQQ)',
      'report-subject': 'Fund',
      'report-frequency': 'Monthly',
      'report-series': 'Morning Note',
    };
    for (const [id, text] of Object.entries(texts)) expect(page(fixture).text(id)).toBe(text);
    expect(page(fixture).text('key-fact')).toContain('Previous rating');

    // A report on a company of the list, with none of them: no empty place.
    open();
    for (const id of Object.keys(texts)) expect(page(fixture).has(id)).withContext(id).toBeFalse();
  });

  it('Read aloud: the stored summary is read without its kind', () => {
    const spoken = () => part(StubReadAloudComponent).text;
    open();
    expect(spoken()).toBe(REPORT.summary!.text);
    open({ summary: { ...REPORT.summary!, source: 'generated' } });
    expect(spoken()).toBe(REPORT.summary!.text);
  });

  it('The summary: the text, the pages and who wrote it, and no turn is sent', () => {
    open();
    expect(page(fixture).text('summary-source')).toBe('Analyst summary');
    expect(page(fixture).text('summary-text')).toBe(REPORT.summary!.text);
    expect(page(fixture).texts('summary-page')).toEqual(['p. 1', 'p. 2']);
    expect(doubles.runner.run).not.toHaveBeenCalled();
  });

  it('The summary: a generated one has the label and no page', () => {
    open({
      summary: { source: 'generated', text: 'Carloads rose.', page_from: null, page_to: null },
    });
    expect(page(fixture).text('summary-source')).toBe(
      'AI-generated summary, not a research report. Verify against the source.',
    );
    expect(page(fixture).has('summary-page')).toBeFalse();
  });

  it('A sentence with markup: the screen shows the characters', () => {
    const text = '<img src=x onerror=alert(1)>';
    open({ summary: { source: 'analyst', text, page_from: 1, page_to: 1 } });
    expect(page(fixture).text('summary-text')).toBe(text);
    expect((fixture.nativeElement as HTMLElement).querySelector('img')).toBeNull();
  });

  it('A report with no stored summary: the user asks for one', () => {
    open({ has_summary: false, summary: null });
    expect(page(fixture).text('no-summary')).toBe('No summary is stored for this report.');
    page(fixture).click('summarise');
    expect(doubles.runner.run).toHaveBeenCalledOnceWith({
      origin: 'report',
      action: 'summary_short',
      scope: { document_id: 'RPT000123' },
      suggestions: false,
    });
    expect(part(StubTurnComponent).turn).toEqual(TURN);
    expect(page(fixture).has('no-summary')).toBeFalse();
  });

  it('A longer summary: sends one turn and shows its blocks', () => {
    open();
    page(fixture).click('summary-long');
    expect(doubles.runner.run).toHaveBeenCalledOnceWith({
      origin: 'report',
      action: 'summary_long',
      scope: { document_id: 'RPT000123' },
      suggestions: false,
    });
    expect(part(StubTurnComponent).turn.blocks).toEqual(TURN.blocks);
    expect(page(fixture).all('summary-long')[0].getAttribute('aria-pressed')).toBe('true');

    page(fixture).click('summary-short');
    expect(page(fixture).has('summary-text')).toBeTrue();
    page(fixture).click('summary-long');
    expect(doubles.runner.run).toHaveBeenCalledTimes(1);
  });

  it('The summary: the user hides it and shows it again, and no turn is sent', () => {
    open();
    const body = () => fixture.nativeElement.querySelector('#summary-body') as HTMLElement;
    const toggle = () => page(fixture).all('summary-toggle')[0];
    page(fixture).click('summary-toggle');
    expect(body().hidden).toBeTrue();
    expect(toggle().getAttribute('aria-expanded')).toBe('false');
    expect(page(fixture).has('report-ask')).toBeTrue();
    page(fixture).click('summary-toggle');
    expect(body().hidden).toBeFalse();
    expect(toggle().getAttribute('aria-expanded')).toBe('true');
    expect(doubles.runner.run).not.toHaveBeenCalled();
  });

  it('A page link: of the summary, of a key fact and of an answer moves the viewer', () => {
    open();
    page(fixture).all('summary-page')[1].click();
    fixture.detectChanges();
    expect(viewer().page).toBe(2);

    page(fixture).all('key-fact')[2].querySelector('button')!.click();
    fixture.detectChanges();
    expect(viewer().page).toBe(3);

    viewer().pageChange.emit(5);
    part(StubAskBoxComponent).ask.emit({ text: 'What is the target based on?' });
    fixture.detectChanges();
    expect(viewer().page).toBe(5);
    part(StubTurnComponent).openSource.emit(SOURCE);
    fixture.detectChanges();
    expect(viewer().page).toBe(3);
    expect(viewer().highlight).toBe(SOURCE.quote);
    // The same source again: the viewer is asked to show its mark again.
    expect(viewer().marks).toBe(0);
    part(StubTurnComponent).openSource.emit(SOURCE);
    expect(viewer().marks).toBe(1);
    // The summary of the whole report is no text of the file.
    part(StubTurnComponent).openSource.emit({ ...SOURCE, whole_report: true });
    fixture.detectChanges();
    expect(viewer().highlight).toBeNull();
  });

  it('opens at the page of the address, with the cited text of the link marked', () => {
    query.next(convertToParamMap({ page: '4' }));
    spyOn(TestBed.inject(Location), 'getState').and.returnValue({ highlight: 'a quote' });
    open();
    expect(viewer().page).toBe(4);
    expect(viewer().highlight).toBe('a quote');
  });

  it('A page link: brings the viewer into sight, also when its page does not change', () => {
    open();
    const scroll = spyOn(
      fixture.debugElement.query(By.directive(StubViewerComponent)).nativeElement as HTMLElement,
      'scrollIntoView',
    );
    page(fixture).all('summary-page')[0].click();
    expect(viewer().page).toBe(1);
    expect(scroll).toHaveBeenCalledTimes(1);
  });

  it('A page link with the PDF under the text: a control and Escape lead back to the link', fakeAsync(() => {
    open();
    const host = fixture.nativeElement as HTMLElement;
    document.body.append(host);
    host.style.width = '500px'; // one column
    for (const leave of [
      () => page(fixture).click('back-to-text'),
      () => document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' })),
    ]) {
      const link = page(fixture).all('summary-page')[0];
      link.focus();
      link.click();
      fixture.detectChanges();
      tick();
      expect(document.activeElement).toBe(page(fixture).all('back-to-text')[0]);
      leave();
      fixture.detectChanges();
      expect(document.activeElement).toBe(link);
      expect(page(fixture).has('back-to-text')).toBeFalse();
    }
  }));

  it('The way back: names the screen that the user came from', () => {
    const state = spyOn(TestBed.inject(Location), 'getState');
    for (const [back, text, href] of [
      [undefined, 'Back to reports', '/reports'],
      ['/coverage?sector=Rail', 'Back to coverage', '/coverage?sector=Rail'],
      ['/results/RPT000124', 'Back to results', '/results/RPT000124'],
      ['https://example.com/', 'Back to reports', '/reports'],
    ] as const) {
      state.and.returnValue({ back });
      open();
      const link = page(fixture).all('back')[0];
      expect(link.textContent).toBe(text);
      expect(link.getAttribute('href')).toBe(href);
    }
  });

  it('keeps the page inside the report when the address changes', () => {
    open();
    for (const [typed, shown] of [
      ['99', 5],
      ['3', 3],
      ['0', 1],
      ['-2', 1],
    ] as const) {
      query.next(convertToParamMap({ page: typed }));
      fixture.detectChanges();
      expect(viewer().page).withContext(typed).toBe(shown);
    }
  });

  it('keeps the page of the address when another, longer report opens', () => {
    open({ page_count: 2 });
    doubles.api.getReport.and.returnValue(of({ ...REPORT, document_id: 'RPT000125' }));
    query.next(convertToParamMap({ page: '4' })); // the router tells the page first
    path.next(convertToParamMap({ document_id: 'RPT000125' }));
    fixture.detectChanges();
    expect(viewer().page).toBe(4);
  });

  it('opens at page 1 when the page of the address is not a number', () => {
    query.next(convertToParamMap({ page: 'x' }));
    open();
    expect(viewer().page).toBe(1);
  });

  it('Key facts: each with its value and page', () => {
    open();
    const rows = page(fixture).all('key-fact').map(page(fixture).cells);
    expect(rows).toEqual([
      ['Rating', 'Rating A', 'p. 1'],
      ['Price target', '$36.00', 'p. 1'],
      ['Horizon', '12 months', 'p. 3'],
    ]);
  });

  it('Key facts: a report with no box', () => {
    open({ key_facts: [], company: null });
    expect(page(fixture).text('key-facts')).toContain('No key facts were read from this report.');
  });

  it('A restricted report: nothing of the report is shown', () => {
    doubles.api.getReport.and.returnValue(refuse(403, 'restricted'));
    show();
    expect(page(fixture).text('report-not-available')).toBe('This report is not available.');
    expect(page(fixture).has('report-header')).toBeFalse();
    expect(viewer()).toBeUndefined();
    expect(part(StubAskBoxComponent)).toBeUndefined();
  });

  it('The starter questions are asked for with the report: before `getReport` answers', () => {
    const detail = new Subject<ReportDetail>();
    doubles.api.getReport.and.returnValue(detail);
    doubles.api.listStarters.and.returnValue(
      of({ items: [{ suggestion_id: 's1', text: 'What are the key points?', kind: 'starter' }] }),
    );
    show();
    expect(doubles.api.listStarters).toHaveBeenCalledOnceWith({
      screen: 'report',
      document_id: 'RPT000123',
    });
    detail.next(REPORT);
    fixture.detectChanges();
    // They came first, and wait for the question box.
    expect(part(StubAskBoxComponent).starters.length).toBe(1);
    expect(doubles.api.listStarters).toHaveBeenCalledTimes(1);
  });

  it('Another report opens before the starter questions arrived: the first ones are never shown', () => {
    const first = new Subject<StarterList>();
    doubles.api.listStarters.and.returnValues(first, new Subject<StarterList>());
    open();
    doubles.api.getReport.and.returnValue(of({ ...REPORT, document_id: 'RPT000124' }));
    path.next(convertToParamMap({ document_id: 'RPT000124' }));
    fixture.detectChanges();
    expect(first.observed).toBeFalse();
    first.next({ items: [{ suggestion_id: 's1', text: 'What are the key points?', kind: 'starter' }] });
    fixture.detectChanges();
    expect(part(StubAskBoxComponent).starters).toEqual([]);
  });

  it('The file is asked for with the report: before `getReport` answers, and once', () => {
    const detail = new Subject<ReportDetail>();
    const file = new Subject<Blob>();
    doubles.api.getReport.and.returnValue(detail);
    doubles.files.get.and.returnValue(file);
    show();
    expect(doubles.files.get).toHaveBeenCalledOnceWith('RPT000123');
    expect(file.observed).toBeTrue();
    expect(viewer()).toBeUndefined();

    file.next(PDF); // the file can arrive first: it waits for the viewer
    file.complete();
    detail.next(REPORT);
    fixture.detectChanges();
    const taken: Blob[] = [];
    const started = viewer().startedFile!;
    started.take('RPT000123')!.subscribe((blob) => taken.push(blob));
    expect(taken).toEqual([PDF]);
    expect(started.take('RPT000123')).toBeNull();
    expect(doubles.files.get).toHaveBeenCalledTimes(1);
  });

  it('Another report opens before the file arrived: the first file is never shown', () => {
    const first = new Subject<Blob>();
    const second = new Subject<Blob>();
    doubles.files.get.and.returnValues(first, second, first);
    open();
    doubles.api.getReport.and.returnValue(of({ ...REPORT, document_id: 'RPT000124' }));
    path.next(convertToParamMap({ document_id: 'RPT000124' }));
    fixture.detectChanges();
    expect(first.observed).toBeFalse();
    expect(viewer().document_id).toBe('RPT000124');
    expect(doubles.files.get.calls.mostRecent().args).toEqual(['RPT000124']);

    const taken: Blob[] = [];
    const started = viewer().startedFile!;
    expect(started.take('RPT000123')).toBeNull();
    started.take('RPT000124')!.subscribe((blob) => taken.push(blob));
    first.next(new Blob(['%PDF first']));
    second.next(PDF);
    expect(taken).toEqual([PDF]);

    // A second open of the first report asks for its file again.
    path.next(convertToParamMap({ document_id: 'RPT000123' }));
    expect(doubles.files.get.calls.allArgs()).toEqual([
      ['RPT000123'],
      ['RPT000124'],
      ['RPT000123'],
    ]);
    expect(second.observed).toBeFalse();
  });

  it('A restricted report: the file request is cancelled, also when the report failed', () => {
    for (const reply of [refuse(403, 'restricted'), refuse(500, 'service_problem')]) {
      const file = new Subject<Blob>();
      doubles.files.get.and.returnValue(file);
      doubles.api.getReport.and.returnValue(reply);
      show();
      expect(file.observed).toBeFalse();
      expect(viewer()).toBeUndefined();
      expect(fixture.componentInstance.startedFile).toBeNull();
    }
  });

  it('cancels the file request when the screen closes', () => {
    const file = new Subject<Blob>();
    doubles.files.get.and.returnValue(file);
    open();
    expect(file.observed).toBeTrue();
    fixture.destroy();
    expect(file.observed).toBeFalse();
  });

  it('says the same of a report that is not found', () => {
    doubles.api.getReport.and.returnValue(refuse(404, 'not_found'));
    show();
    expect(page(fixture).has('report-not-available')).toBeTrue();
  });

  it('A newer report exists: the header links to it, and the link loads it', () => {
    open({
      newer_report: {
        document_id: 'RPT000124',
        title: 'ZZRL: Target raised',
        published_at: '2025-09-26T06:00:00Z',
      },
    });
    const link = page(fixture).all('newer-report')[0];
    expect(link.getAttribute('href')).toContain('/reports/RPT000124');
    expect(link.textContent).toContain('26 Sep 2025');

    part(StubAskBoxComponent).ask.emit({ text: 'A question on the old report' });
    path.next(convertToParamMap({ document_id: 'RPT000124' }));
    fixture.detectChanges();
    expect(doubles.api.getReport.calls.mostRecent().args).toEqual(['RPT000124']);
    expect(part(StubTurnComponent)).toBeUndefined();
  });

  it('A call fails: a fixed text and a retry, and no text of the server', () => {
    doubles.api.getReport.and.returnValue(refuse(500, 'service_problem'));
    show();
    expect(page(fixture).text('load-failed')).toContain('This could not be loaded.');
    expect(page(fixture).everything()).not.toContain('Server text');
    doubles.api.getReport.and.returnValue(of(REPORT));
    page(fixture).all('load-failed')[0].querySelector('button')!.click();
    fixture.detectChanges();
    expect(page(fixture).has('report-header')).toBeTrue();
    expect(doubles.loader.stop).toHaveBeenCalledWith('report');
  });

  it('asks about this report only, and keeps the conversation', () => {
    doubles.api.listStarters.and.returnValue(
      of({ items: [{ suggestion_id: 's1', text: 'What are the key points?', kind: 'starter' }] }),
    );
    open();
    const box = part(StubAskBoxComponent);
    expect(doubles.api.listStarters).toHaveBeenCalledOnceWith({
      screen: 'report',
      document_id: 'RPT000123',
    });
    expect(box.starters.length).toBe(1);
    box.ask.emit({ text: 'What are the key points?', suggestion_id: 's1' });
    box.ask.emit({ text: 'And the risks?' });
    expect(doubles.runner.run.calls.allArgs()).toEqual([
      [
        {
          origin: 'report',
          question: 'What are the key points?',
          scope: { document_id: 'RPT000123' },
          conversation_id: null,
          suggestion_id: 's1',
        },
      ],
      [
        {
          origin: 'report',
          question: 'And the risks?',
          scope: { document_id: 'RPT000123' },
          conversation_id: TURN.conversation_id,
          suggestion_id: null,
        },
      ],
    ]);
  });

  it('From a report to all reports: the ask screen gets the question', () => {
    open();
    const navigate = spyOn(TestBed.inject(Router), 'navigate').and.resolveTo(true);
    part(StubAskBoxComponent).ask.emit({ text: 'What is the target based on?' });
    fixture.detectChanges();
    part(StubTurnComponent).askAllReports.emit();
    expect(navigate).toHaveBeenCalledOnceWith([TestBed.inject(ViewService).askRoute], {
      state: { question: 'What is the target based on?' },
    });
  });

  it('shows a source that is not a page of this report in the list', fakeAsync(() => {
    open();
    part(StubAskBoxComponent).ask.emit({ text: 'What is the current target?' });
    fixture.detectChanges();
    part(StubTurnComponent).openSource.emit({ ...SOURCE, no: 2, kind: 'fact', document_id: null });
    fixture.detectChanges();
    tick();
    expect(part(StubSourcesComponent).active).toBe(2);
    expect(part(StubSourcesComponent).focusActive).toHaveBeenCalled();
    expect(viewer().page).toBe(1);
  }));

  it('opens a source of another report at its page', () => {
    open();
    const navigate = spyOn(TestBed.inject(Router), 'navigate').and.resolveTo(true);
    part(StubAskBoxComponent).ask.emit({ text: 'Q' });
    fixture.detectChanges();
    part(StubSourcesComponent).openReport.emit({ ...SOURCE, document_id: 'RPT000124' });
    expect(navigate).toHaveBeenCalledOnceWith(['/reports', 'RPT000124'], {
      queryParams: { page: 3 },
      state: { highlight: SOURCE.quote },
    });
  });
});

describe('The report screen keeps the questions of the user', () => {
  const CONVERSATION = TURN.conversation_id;
  const FIRST: ShownTurn = { ...TURN, turn_id: 'first', question: 'First?' };
  const SECOND: ShownTurn = { ...TURN, turn_id: 'second', question: 'Second?' };
  const RUNNING: ShownTurn = { ...SECOND, status: 'running', blocks: [], sources: [], checks: null };
  const LISTED: ConversationSummary = {
    conversation_id: CONVERSATION,
    title: 'First?',
    started_at: TURN.created_at,
    turn_count: 2,
    document_id: 'RPT000123',
  };

  let doubles: ReturnType<typeof serviceDoubles>;
  let fixture: ComponentFixture<ReportComponent>;
  let path: BehaviorSubject<ReturnType<typeof convertToParamMap>>;
  let session: BehaviorSubject<typeof SESSION | null>;

  const parts = <T>(type: Type<T>) =>
    fixture.debugElement.queryAll(By.directive(type)).map((one) => one.componentInstance as T);
  const box = () => parts(StubAskBoxComponent)[0];
  const questions = () => page(fixture).texts('asked-question');
  const list = (...items: ConversationSummary[]) => of({ items } as ConversationList);
  const holds = (...turns: ShownTurn[]) =>
    of({ conversation_id: CONVERSATION, turns } as Conversation);
  const refuse = (status: number) => throwError(() => new HttpErrorResponse({ status }));

  function open(): void {
    fixture = TestBed.createComponent(ReportComponent);
    fixture.detectChanges();
  }

  function ask(text: string): void {
    box().ask.emit({ text });
    fixture.detectChanges();
  }

  beforeEach(() => {
    doubles = serviceDoubles();
    doubles.api.getReport.and.returnValue(of(REPORT));
    doubles.api.listConversations.and.returnValue(list(LISTED));
    doubles.api.getConversation.and.returnValue(holds(FIRST, SECOND));
    path = new BehaviorSubject(convertToParamMap({ document_id: 'RPT000123' }));
    session = new BehaviorSubject<typeof SESSION | null>(SESSION);
    TestBed.configureTestingModule({
      declarations: [ReportComponent, StubViewerComponent, ...ANSWER_STUBS],
      imports: [InViewModule, RouterModule.forRoot([])],
      providers: [
        ...doubles.providers,
        { provide: SessionService, useValue: { state$: session } },
        {
          provide: ActivatedRoute,
          useValue: { paramMap: path, queryParamMap: of(convertToParamMap({})) },
        },
      ],
    });
  });

  it('Two questions on one report: both show, the second one first, in one conversation', () => {
    doubles.api.listConversations.and.returnValue(list());
    doubles.runner.run.and.returnValues(of(FIRST), of(SECOND));
    open();
    ask('First?');
    ask('Second?');
    expect(questions()).toEqual(['Second?', 'First?']);
    expect(doubles.runner.run.calls.allArgs().map(([sent]) => sent.conversation_id)).toEqual([
      null,
      CONVERSATION,
    ]);
    // The suggestions belong to the newest question.
    expect(page(fixture).all('asked-answer')[0].querySelector('aia-suggestions')).not.toBeNull();
    expect(page(fixture).all('asked-answer')[1].querySelector('aia-suggestions')).toBeNull();
    // The older answer is closed, and its question opens it.
    const turns = () => page(fixture).all('asked-answer').map((one) => !!one.querySelector('aia-turn'));
    expect(turns()).toEqual([true, false]);
    page(fixture).click('asked-toggle');
    expect(turns()).toEqual([true, true]);
    page(fixture).click('asked-toggle');
    expect(turns()).toEqual([true, false]);
  });

  it('The sources and the checks of an answer are closed until the user asks for them', () => {
    doubles.api.listConversations.and.returnValue(list());
    doubles.runner.run.and.returnValue(of(FIRST));
    open();
    ask('First?');
    const shown = () => fixture.nativeElement.querySelector('.evidence').hidden === false;
    expect(shown()).toBeFalse();
    page(fixture).click('asked-evidence');
    expect(shown()).toBeTrue();
    page(fixture).click('asked-evidence');
    expect(shown()).toBeFalse();
    // A source of another report shows in the list: the list opens for it.
    parts(StubTurnComponent)[0].openSource.emit({ ...SOURCE, document_id: 'RPT000999' });
    fixture.detectChanges();
    expect(shown()).toBeTrue();
  });

  it('The questions of a report that is opened again: they show, and the next one goes on', () => {
    // What the view goes to, and whether it follows the end: for each question that shows.
    const moves = () =>
      fixture.debugElement
        .queryAll(By.css('[data-testid="asked-answer"]'))
        .map((answer) => answer.injector.get(InViewDirective))
        .map(({ aiaInView, follow }) => [aiaInView, follow]);
    open();
    expect(doubles.api.getConversation).toHaveBeenCalledOnceWith(CONVERSATION);
    expect(questions()).toEqual(['Second?', 'First?']);
    expect(moves()).withContext('the view stays').toEqual([
      [null, false],
      [null, false],
    ]);
    doubles.runner.run.and.returnValue(of({ ...TURN, turn_id: 'third', question: 'Third?' }));
    ask('Third?');
    expect(doubles.runner.run.calls.mostRecent().args[0].conversation_id).toBe(CONVERSATION);
    expect(questions()).toEqual(['Third?', 'Second?', 'First?']);
    expect(moves()[0]).toEqual(['third', true]);
  });

  it('The stream fails: an earlier question is asked again, with its scope', () => {
    const scope = { document_id: 'RPT000123' };
    const failed: ShownTurn = { ...FIRST, status: 'failed', blocks: [], origin: 'report', scope };
    doubles.api.getConversation.and.returnValue(holds(failed, SECOND));
    doubles.runner.run.and.returnValue(of({ ...FIRST, turn_id: 'third' }));
    open();
    parts(StubTurnComponent)[1].again.emit();
    fixture.detectChanges();
    expect(doubles.runner.run).toHaveBeenCalledOnceWith({
      origin: 'report',
      question: 'First?',
      scope,
      company_key: null,
      conversation_id: CONVERSATION,
    });
    expect(questions()).toEqual(['First?', 'Second?', 'First?']);
  });

  it('takes the newest conversation on this report, and no summary of it', () => {
    doubles.api.listConversations.and.returnValue(
      list(
        { ...LISTED, conversation_id: 'all', document_id: null },
        { ...LISTED, conversation_id: 'other', document_id: 'RPT000124' },
        LISTED,
        { ...LISTED, conversation_id: 'older' },
      ),
    );
    const summary: ShownTurn = { ...TURN, turn_id: 's', question: null, action: 'summary_long' };
    const wide: ShownTurn = { ...SECOND, scope: null };
    doubles.api.getConversation.and.returnValue(holds(summary, FIRST, wide));
    open();
    expect(doubles.api.getConversation).toHaveBeenCalledOnceWith(CONVERSATION);
    expect(questions()).toEqual(['Second?', 'First?']);
    // The conversation went on over all reports on the ask screen: the line says so.
    const answers = page(fixture).texts('asked-answer');
    expect(answers[0]).toContain('Question. Scope: all reports');
    expect(answers[1]).toContain('Question. Scope: this report');
  });

  it('A report with no question of the user: no turn shows, and none is asked for', () => {
    doubles.api.listConversations.and.returnValue(list({ ...LISTED, document_id: null }));
    open();
    expect(questions()).toEqual([]);
    expect(page(fixture).has('asked-loading')).toBeFalse();
    expect(doubles.api.getConversation).not.toHaveBeenCalled();
  });

  it('The earlier questions are on their way: a question of that time waits, and joins them', () => {
    const reply = new Subject<Conversation>();
    const states = new Subject<ShownTurn>();
    doubles.api.getConversation.and.returnValue(reply);
    doubles.runner.follow.and.returnValue(states);
    doubles.runner.run.and.returnValue(of({ ...TURN, turn_id: 'third', question: 'Third?' }));
    open();
    expect(page(fixture).text('asked-loading')).toBe('Loading your earlier questions…');
    expect(box().busy).toBeFalse();
    ask('Third?');
    expect(box().busy).toBeTrue();
    reply.next({ conversation_id: CONVERSATION, turns: [FIRST, RUNNING], ratings: {} });
    reply.complete();
    fixture.detectChanges();
    expect(page(fixture).has('asked-loading')).toBeFalse();
    expect(questions()).toEqual(['Second?', 'First?']);
    expect(doubles.runner.run).not.toHaveBeenCalled();
    states.next(SECOND);
    states.complete();
    fixture.detectChanges();
    expect(doubles.runner.run.calls.mostRecent().args[0].conversation_id).toBe(CONVERSATION);
    expect(questions()).toEqual(['Third?', 'Second?', 'First?']);
    expect(box().busy).toBeFalse();
  });

  it('drops a question that waits when another report opens', () => {
    const reply = new Subject<Conversation>();
    doubles.api.getConversation.and.returnValue(reply);
    open();
    ask('Third?');
    path.next(convertToParamMap({ document_id: 'RPT000124' }));
    fixture.detectChanges();
    expect(reply.observed).toBeFalse();
    expect(box().busy).toBeFalse();
    expect(doubles.runner.run).not.toHaveBeenCalled();
  });

  it('A report is opened again while its answer runs: a later one goes on to its end', () => {
    const states = new Subject<ShownTurn>();
    doubles.api.getConversation.and.returnValue(holds(FIRST, RUNNING));
    doubles.runner.follow.and.returnValue(states);
    open();
    expect(doubles.runner.follow).toHaveBeenCalledOnceWith(RUNNING);
    expect(box().busy).toBeTrue();
    ask('Third?');
    expect(doubles.runner.run).not.toHaveBeenCalled();
    states.next(SECOND);
    states.complete();
    fixture.detectChanges();
    expect(box().busy).toBeFalse();
    page(fixture).click('asked-toggle');
    expect(parts(StubTurnComponent).map(({ turn }) => turn.status)).toEqual(['answered', 'answered']);
    expect(questions()).toEqual(['Second?', 'First?']);
  });

  it('A report is opened again while its answer runs: the first one, which no list holds', () => {
    doubles.api.listConversations.and.returnValue(list());
    doubles.runner.run.and.returnValue(new BehaviorSubject(RUNNING));
    open();
    ask('Second?');
    // Another report opens on the same screen, and this one again.
    path.next(convertToParamMap({ document_id: 'RPT000124' }));
    fixture.detectChanges();
    expect(questions()).toEqual([]);
    expect(doubles.api.getConversation).not.toHaveBeenCalled();
    doubles.api.getConversation.and.returnValue(holds(RUNNING));
    path.next(convertToParamMap({ document_id: 'RPT000123' }));
    fixture.detectChanges();
    expect(doubles.api.getConversation).toHaveBeenCalledOnceWith(CONVERSATION);
    expect(questions()).toEqual(['Second?']);
    // The screen closes. The next user of this page finds nothing.
    fixture.destroy();
    session.next(null);
    session.next(SESSION);
    doubles.api.getConversation.calls.reset();
    open();
    expect(doubles.api.getConversation).not.toHaveBeenCalled();
  });

  it('An earlier answer on a report that may not be shown now: its question, with the decline', () => {
    const closed: ShownTurn = {
      ...FIRST,
      status: 'declined',
      blocks: [],
      sources: [],
      decline: { reason: 'restricted', text: 'Restricted now.', offer: null },
    };
    doubles.api.getConversation.and.returnValue(holds(closed, SECOND));
    open();
    expect(questions()).toEqual(['Second?', 'First?']);
    page(fixture).click('asked-toggle');
    expect(parts(StubTurnComponent)[1].turn).toEqual(closed);
    expect(parts(StubSourcesComponent).length).toBe(1);
  });

  it('The deleted conversation of a report: the open report closes it, and starts a new one', () => {
    open();
    const conversations = TestBed.inject(ConversationListService);
    conversations.deleted.next('another');
    fixture.detectChanges();
    expect(questions()).toEqual(['Second?', 'First?']);
    conversations.deleted.next(CONVERSATION);
    fixture.detectChanges();
    expect(questions()).toEqual([]);
    ask('New?');
    expect(doubles.runner.run.calls.mostRecent().args[0].conversation_id).toBeNull();
  });

  it('The earlier questions of a report cannot be loaded: a text, a retry, and the box works', () => {
    doubles.api.getConversation.and.returnValue(refuse(500));
    open();
    expect(page(fixture).text('asked-failed')).toBe(
      'Your earlier questions could not be loaded.Try again',
    );
    expect(page(fixture).has('report-header')).toBeTrue();
    expect(box().busy).toBeFalse();

    doubles.api.getConversation.and.returnValue(holds(FIRST));
    page(fixture).all('asked-failed')[0].querySelector('button')!.click();
    fixture.detectChanges();
    expect(page(fixture).has('asked-failed')).toBeFalse();
    expect(questions()).toEqual(['First?']);

    // 404: the user deleted it in another tab.
    doubles.api.getConversation.and.returnValue(refuse(404));
    open();
    expect(page(fixture).has('asked-failed')).toBeFalse();
    expect(questions()).toEqual([]);

    doubles.api.listConversations.and.returnValue(refuse(500));
    open();
    doubles.runner.run.and.returnValue(of(FIRST));
    ask('First?');
    expect(doubles.runner.run.calls.mostRecent().args[0].conversation_id).toBeNull();
    expect(page(fixture).has('asked-failed')).toBeFalse();
  });

  it('marks a source under its own question, and rates and copies that answer', fakeAsync(() => {
    open();
    page(fixture).click('asked-toggle');
    const older = parts(StubTurnComponent)[1];
    older.openSource.emit({ ...SOURCE, document_id: 'RPT000124' });
    fixture.detectChanges();
    tick();
    expect(parts(StubSourcesComponent).map(({ active }) => active)).toEqual([null, 1]);
    older.feedback.emit({ rating: 'up' });
    older.copy.emit();
    expect(doubles.runner.rate).toHaveBeenCalledOnceWith('first', { rating: 'up' });
    expect(doubles.api.recordCopy).toHaveBeenCalledOnceWith('first');
    const navigate = spyOn(TestBed.inject(Router), 'navigate').and.resolveTo(true);
    older.askAllReports.emit();
    expect(navigate).toHaveBeenCalledOnceWith([TestBed.inject(ViewService).askRoute], { state: { question: 'First?' } });
  }));

  it('A restricted report: the read of the earlier questions ends', () => {
    const reply = new Subject<Conversation>();
    doubles.api.getConversation.and.returnValue(reply);
    doubles.api.getReport.and.returnValue(refuse(403));
    open();
    expect(reply.observed).toBeFalse();
  });
});

describe('ReportComponent with the turn runner', () => {
  afterEach(() => localStorage.removeItem('aia.suggestions'));

  it('A summary asks for no follow-up: also when the user has the suggestions on', () => {
    localStorage.setItem('aia.suggestions', 'on');
    const doubles = serviceDoubles();
    doubles.api.getReport.and.returnValue(of({ ...REPORT, has_summary: false, summary: null }));
    TestBed.configureTestingModule({
      declarations: [ReportComponent, StubViewerComponent, ...ANSWER_STUBS],
      imports: [InViewModule, RouterModule.forRoot([])],
      providers: [
        // The runner itself: with the suggestions on, it sends a request as the screen made it.
        ...doubles.providers.filter(({ provide }) => provide !== TurnRunnerService),
        {
          provide: ActivatedRoute,
          useValue: {
            paramMap: of(convertToParamMap({ document_id: 'RPT000123' })),
            queryParamMap: of(convertToParamMap({})),
          },
        },
      ],
    });
    const fixture = TestBed.createComponent(ReportComponent);
    fixture.detectChanges();
    page(fixture).click('summarise');
    page(fixture).click('summary-long');
    expect(doubles.api.createTurn.calls.allArgs()).toEqual([
      [
        {
          origin: 'report',
          action: 'summary_short',
          scope: { document_id: 'RPT000123' },
          suggestions: false,
        },
      ],
      [
        {
          origin: 'report',
          action: 'summary_long',
          scope: { document_id: 'RPT000123' },
          suggestions: false,
        },
      ],
    ]);
  });
});

describe('ReportComponent with its viewer', () => {
  it('The file is asked for with the report: the viewer shows it with no second call', () => {
    const doubles = serviceDoubles();
    const detail = new Subject<ReportDetail>();
    const file = new Subject<Blob>();
    doubles.api.getReport.and.returnValue(detail);
    doubles.files.get.and.returnValue(file);
    TestBed.configureTestingModule({
      declarations: [ReportComponent, ReportViewerComponent, ...ANSWER_STUBS],
      imports: [InViewModule, RouterModule.forRoot([])],
      providers: [
        ...doubles.providers,
        { provide: NgxExtendedPdfViewerService, useValue: {} },
        {
          provide: ActivatedRoute,
          useValue: {
            paramMap: of(convertToParamMap({ document_id: 'RPT000123' })),
            queryParamMap: of(convertToParamMap({})),
          },
        },
      ],
      schemas: [NO_ERRORS_SCHEMA], // the library of the PDF is not loaded
    });
    const fixture = TestBed.createComponent(ReportComponent);
    fixture.detectChanges();
    expect(file.observed).toBeTrue();

    detail.next(REPORT);
    fixture.detectChanges();
    file.next(PDF);
    file.complete();
    fixture.detectChanges();
    const library = (fixture.nativeElement as HTMLElement).querySelector<
      HTMLElement & { src?: Blob }
    >('ngx-extended-pdf-viewer');
    expect(library?.src).toBe(PDF);
    expect(doubles.files.get).toHaveBeenCalledOnceWith('RPT000123');
  });
});
