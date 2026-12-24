import { Location } from '@angular/common';
import { HttpErrorResponse } from '@angular/common/http';
import { Component, EventEmitter, Input, Output, Type } from '@angular/core';
import { ComponentFixture, fakeAsync, TestBed, tick } from '@angular/core/testing';
import { By } from '@angular/platform-browser';
import { ActivatedRoute, convertToParamMap, Router, RouterModule } from '@angular/router';
import { BehaviorSubject, of, throwError } from 'rxjs';

import { ApiErrorCode, ReportDetail } from '../core/api.types';
import { PIPELINES, REPORT, SOURCE, TURN } from '../shared/report-viewer/sample-replies';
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

@Component({ selector: 'aia-report-viewer', standalone: false, template: '' })
class StubViewerComponent {
  @Input() document_id = '';
  @Input() page = 1;
  @Input() highlight: string | null = null;
  @Output() readonly pageChange = new EventEmitter<number>();
}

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
      imports: [RouterModule.forRoot([])],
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

  it('Read aloud: the stored summary is read with its kind first', () => {
    const spoken = () => part(StubReadAloudComponent).text;
    open();
    expect(spoken()).toBe(
      'Analyst summary.\nVolumes at Sample Rail Co. rose more than we forecast.',
    );
    open({ summary: { ...REPORT.summary!, source: 'generated' } });
    expect(spoken()).toContain('AI-generated summary, not a research report.');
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
    });
    expect(part(StubTurnComponent).turn.blocks).toEqual(TURN.blocks);
    expect(page(fixture).all('summary-long')[0].getAttribute('aria-pressed')).toBe('true');

    page(fixture).click('summary-short');
    expect(page(fixture).has('summary-text')).toBeTrue();
    page(fixture).click('summary-long');
    expect(doubles.runner.run).toHaveBeenCalledTimes(1);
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
    expect(doubles.api.listStarters).not.toHaveBeenCalled();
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
    expect(navigate).toHaveBeenCalledOnceWith(['/ask'], {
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
