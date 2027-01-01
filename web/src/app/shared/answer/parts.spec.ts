import { Clipboard } from '@angular/cdk/clipboard';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { Type } from '@angular/core';
import { ComponentFixture, fakeAsync, TestBed, tick } from '@angular/core/testing';
import { By } from '@angular/platform-browser';

import { Block, FeedbackRequest, Source } from '../../core/api.types';
import { ShownTurn } from '../../core/turn-runner.service';
import { AnswerModule } from './answer.module';
import { AskBoxComponent, AskEvent } from './ask-box.component';
import { ChecksComponent, checkSummary } from './checks.component';
import {
  askAllReports,
  block,
  checks,
  clarify,
  notice,
  source,
  starter,
  suggestion,
  turn,
} from './samples';
import { SourcesComponent } from './sources.component';
import { SuggestionsComponent } from './suggestions.component';
import { TurnComponent } from './turn.component';
import { UtcPipe } from './utc.pipe';
import { ReadAloudComponent } from './voice.components';

describe('The parts of an answer', () => {
  let page: HTMLElement;

  const parts = (id: string) => [
    ...page.querySelectorAll<HTMLElement>(`[data-testid="${id}"]`),
  ];
  const text = (id: string) => parts(id)[0]?.textContent?.replace(/\s+/g, ' ').trim();

  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [AnswerModule],
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
  });

  function show<T>(type: Type<T>, inputs: Record<string, unknown>): ComponentFixture<T> {
    const fixture = TestBed.createComponent(type);
    for (const [name, value] of Object.entries(inputs)) fixture.componentRef.setInput(name, value);
    page = fixture.nativeElement;
    fixture.detectChanges();
    return fixture;
  }

  describe('aia-turn', () => {
    it('A sentence with markup: shows the characters and runs nothing', () => {
      const markup = '<img src=x onerror=alert(1)>';
      show(TurnComponent, { turn: turn({ blocks: [block({ text: markup })] }) });
      expect(text('text')).toBe(markup);
      expect(page.querySelector('img')).toBeNull();
    });

    it('A running turn: shows the step of the latest status event', () => {
      const running = { status: 'running' as const, blocks: [], record_saved_at: null };
      const fixture = show(TurnComponent, { turn: { ...turn(running), step: 'searching' } });
      expect(text('status')).toBe('Searching the reports…');
      fixture.componentRef.setInput('turn', { ...turn(running), step: 'writing' });
      fixture.detectChanges();
      expect(text('status')).toBe('Writing from the passages…');
      expect(parts('thumbs-up')).toEqual([]);
      expect(parts('stop')).withContext('no screen listens').toEqual([]);
    });

    it('A running turn is stopped: the control tells the screen, and the turn says that it is not complete', () => {
      let stops = 0;
      const running = turn({ status: 'running', record_saved_at: null });
      const fixture = TestBed.createComponent(TurnComponent);
      fixture.componentInstance.stop.subscribe(() => (stops += 1));
      fixture.componentRef.setInput('turn', running);
      page = fixture.nativeElement;
      fixture.detectChanges();
      expect(text('stop')).toBe('Stop');
      parts('stop')[0].click();
      expect(stops).toBe(1);
      fixture.componentRef.setInput('turn', { ...running, stopped: true });
      fixture.detectChanges();
      expect(parts('status')).toEqual([]);
      expect(text('stopped')).toBe(
        'Stopped. This answer is not complete. The assistant may still finish it. The whole answer then shows when you open this conversation again.',
      );
      expect(text('ask-again')).toBe('Ask again');
      expect(parts('edit')).withContext('no screen listens').toEqual([]);
      expect(parts('block').length).withContext('what came stays').toBe(1);
    });

    it('Blocks arrive: each joins the live region with its citations and its view', () => {
      const running = { status: 'running' as const, blocks: [] as Block[] };
      const fixture = show(TurnComponent, { turn: turn(running) });
      const region = parts('answer')[0];
      expect(region.getAttribute('aria-live')).toBe('polite');
      expect(parts('block')).toEqual([]);
      fixture.componentRef.setInput(
        'turn',
        turn({ ...running, blocks: [block({ citations: [1, 2], view: 'management' })] }),
      );
      fixture.detectChanges();
      expect(parts('answer')[0]).toBe(region);
      expect(region.contains(parts('block')[0])).toBeTrue();
      expect(parts('citation').map((item) => item.textContent?.trim())).toEqual(['1', '2']);
      expect(text('view')).toBe('Management view');
      expect(text('source-line')).toBe('From 1 report of the firm.');
    });

    it('An answer does not repeat the AI label', () => {
      const fixture = show(TurnComponent, { turn: turn({ blocks: [block()] }) });
      expect(text('block')).toBeTruthy();
      expect(fixture.nativeElement.textContent).not.toContain(turn().label);
    });

    it('A labelled sentence: shows the text of each label', () => {
      const labels: Block['labels'] = [
        'stale_number',
        'calculated',
        'older_evidence',
        'partial',
        'mixed_attribution',
      ];
      show(TurnComponent, { turn: turn({ blocks: [block({ labels })] }) });
      expect(parts('block-label').map((item) => item.textContent)).toEqual([
        'Newer value on the coverage list',
        'Calculated',
        'Older source',
        'Partial',
        'More than one speaker in the source',
      ]);
      expect(parts('current-value')).withContext('no source holds a value in force').toEqual([]);
    });

    it('A sentence with an older value: the value in force stands under it', () => {
      const current = { rating_name: 'Rating 2', price_target: 38.5, currency: 'USD', as_of: '2025-10-02' };
      const blocks = [block({ labels: ['stale_number'] }), block({ seq: 3, citations: [1] })];
      show(TurnComponent, { turn: turn({ blocks, sources: [source({ current })] }) });
      expect(parts('current-value').length).withContext('only the sentence with the label').toBe(1);
      expect(parts('block')[0].contains(parts('current-value')[0])).toBeTrue();
      expect(text('current-value')).toBe(
        'On the coverage list now: Rating 2, target USD 38.50, as of 2 Oct 2025',
      );
    });

    it('A row of a table: shows as a name and its value', () => {
      const rows = [block({ text: 'Rating | Buy' }), block({ seq: 3, text: 'Net income | 548 | 590' })];
      show(TurnComponent, { turn: turn({ blocks: rows }) });
      expect(parts('text').map((item) => item.textContent?.trim())).toEqual([
        'Rating: Buy',
        'Net income · 548 · 590',
      ]);
    });

    it('A source that is the summary of the whole report: its number is grey and says so', () => {
      const sources = [source(), source({ no: 2, whole_report: true })];
      show(TurnComponent, { turn: turn({ sources, blocks: [block({ citations: [1, 2] })] }) });
      const numbers = parts('citation');
      expect(numbers.map((item) => item.classList.contains('whole'))).toEqual([false, true]);
      expect(numbers.map((item) => item.getAttribute('aria-label'))).toEqual([
        'Show source 1',
        'Show source 2, the summary of the whole report',
      ]);
    });

    it('A citation is chosen: gives the source, and the screen marks its sentences', () => {
      const chosen: Source[] = [];
      const other = block({ seq: 3, text: 'A sentence of another source.', citations: [2] });
      const fixture = show(TurnComponent, { turn: turn({ blocks: [block(), other] }) });
      fixture.componentInstance.openSource.subscribe((item) => chosen.push(item));
      parts('citation')[0].click();
      expect(chosen).toEqual([source()]);
      const marked = () => parts('block').map((item) => item.classList.contains('cited'));
      const on = () => parts('citation').map((item) => item.classList.contains('on'));
      expect([marked(), on()]).toEqual([
        [false, false],
        [false, false],
      ]);
      fixture.componentRef.setInput('active', 1);
      fixture.detectChanges();
      expect([marked(), on()]).toEqual([
        [true, false],
        [true, false],
      ]);
      // A second choice of the chosen number takes the choice away.
      let cleared = 0;
      fixture.componentInstance.clearSource.subscribe(() => (cleared += 1));
      parts('citation')[0].click();
      expect([chosen.length, cleared]).toEqual([1, 1]);
    });

    it('The view of a sentence: one line names the firm view, and a tag marks another view', () => {
      const blocks = [
        block({ citations: [2, 1] }),
        block({ seq: 3, text: 'A sentence of the management.', view: 'management' }),
      ];
      const fixture = show(TurnComponent, { turn: turn({ blocks }) });
      expect(text('view-line')).toBe(
        'Each sentence gives the firm view, as the cited report states it. A tag marks another view.',
      );
      // The tag is text: the number of the sentence leads to the source.
      expect(parts('view').map((item) => [item.tagName, item.textContent?.trim()])).toEqual([
        ['SPAN', 'Management view'],
      ]);
      expect(parts('block')[1].contains(parts('view')[0])).toBeTrue();
      fixture.componentRef.setInput('turn', turn({ blocks: blocks.slice(1) }));
      fixture.detectChanges();
      expect(parts('view-line')).withContext('no sentence of the firm').toEqual([]);
    });

    it('A notice: stands at its place, in the notice style', () => {
      show(TurnComponent, {
        turn: turn({ blocks: [block(), notice, block({ seq: 3, text: 'The last sentence.' })] }),
      });
      const shown = [...page.querySelectorAll('[data-testid="block"], [data-testid="notice"]')];
      expect(shown.map((item) => item.getAttribute('data-testid'))).toEqual([
        'block',
        'notice',
        'block',
      ]);
      expect(shown[1].classList).toContain('notice');
      expect(text('notice')).toBe(notice.text);
    });

    it('A decline: shows the heading, the reason and the offer', () => {
      let all = 0;
      const declined = { status: 'declined' as const, blocks: [], sources: [] };
      const fixture = show(TurnComponent, {
        turn: turn({ ...declined, decline: askAllReports }),
      });
      fixture.componentInstance.askAllReports.subscribe(() => (all += 1));
      expect(text('decline')).toContain('No answer shown');
      expect(text('decline')).toContain('This report does not cover that.');
      parts('ask-all-reports')[0].click();
      expect(all).toBe(1);
      expect(parts('copy')).toEqual([]);
      expect(parts('next-steps')).withContext('the server made an offer').toEqual([]);
    });

    it('A decline after a search: says where the search looked, and leads to the two lists', () => {
      const decline = { reason: 'no_evidence' as const, text: 'No answer in the research.', offer: null };
      const gate = { passed: false, top_score: 1.3, kept: 0, dropped: 46 };
      const declined = turn({
        status: 'declined',
        blocks: [],
        sources: [],
        decline,
        checks: { ...checks, evidence_gate: gate },
      });
      const fixture = show(TurnComponent, { turn: declined, reportCount: 1208 });
      expect(text('searched')).toBe(
        'Searched: the 1,208 reports that you can read. Too little evidence for an answer.',
      );
      const links = [...parts('next-steps')[0].querySelectorAll('a')];
      expect(links.map((link) => [link.textContent?.trim(), link.getAttribute('href')])).toEqual([
        ['Find a report', '#/reports'],
        ['Coverage and ratings', '#/coverage'],
      ]);
      // A question that was stopped before the search has no such line.
      fixture.componentRef.setInput('turn', {
        ...declined,
        checks: { ...checks, evidence_gate: null },
      });
      fixture.detectChanges();
      expect(parts('searched')).toEqual([]);
    });

    it('A clarification: each option is a button with its label', () => {
      const keys: string[] = [];
      const fixture = show(TurnComponent, {
        turn: turn({ status: 'declined', blocks: [], decline: clarify }),
      });
      fixture.componentInstance.chooseOption.subscribe((key) => keys.push(key));
      expect(parts('option').map((item) => item.textContent?.trim())).toEqual([
        'Sample Rail Co. (ZZRL, XZZA)',
        'Sample Rail Holdings Co. (ZZRL, XZZB)',
      ]);
      parts('option')[1].click();
      expect(keys).toEqual(['ZZRL:XZZB']);
      expect(text('decline')).toContain('Choose a company');
      expect(text('decline')).not.toContain('No answer shown');
      fixture.componentRef.setInput('chosen', 'ZZRL:XZZB');
      fixture.detectChanges();
      expect(parts('option')[1].textContent).toContain('(ZZRL, XZZB) · chosen');
    });

    it('The stream fails: shows the fixed text', () => {
      const failed = turn({ status: 'failed', record_saved_at: null });
      const fixture = show(TurnComponent, { turn: { ...failed, blocks: [] } });
      const says = (given: Partial<ShownTurn>) => {
        fixture.componentRef.setInput('turn', { ...failed, ...given });
        fixture.detectChanges();
        return text('failed');
      };
      expect(text('failed')).toBe('The assistant cannot answer at the moment.');
      expect(says({})).toBe(
        'The assistant cannot answer at the moment. This answer is not complete.',
      );
      expect(says({ lost: true })).toBe('The connection was lost. This answer is not complete.');
      expect(says({ lost: true, blocks: [] })).toBe(
        'The connection was lost before an answer came.',
      );
      expect(parts('thumbs-up')).toEqual([]);
    });

    it('A failed turn: its question can be asked again', () => {
      let again = 0;
      const fixture = show(TurnComponent, { turn: turn({ status: 'failed', record_saved_at: null }) });
      fixture.componentInstance.again.subscribe(() => (again += 1));
      expect(text('ask-again')).toBe('Ask again');
      parts('ask-again')[0].click();
      expect(again).toBe(1);
    });

    it('A failed turn whose question the server removed: it cannot be asked again', () => {
      show(TurnComponent, {
        turn: turn({ status: 'failed', question: '[removed]', record_saved_at: null }),
      });
      expect(parts('ask-again')).toEqual([]);
    });

    it('shows a found report with its link and its snippet', () => {
      const hit = {
        document_id: 'RPT000123',
        title: 'ZZRL: Volume recovery',
        doc_kind: 'Company report',
        published_at: '2025-09-25T11:30:00Z',
        company_names: ['Sample Rail Co.'],
        page_count: 8,
        page: 3,
        snippet: { pre: 'The ', hit: 'volume', post: ' recovery' },
        ranker_score: 3.1,
      };
      show(TurnComponent, {
        turn: turn({ blocks: [block({ kind: 'report_hit', citations: [], report_hit: hit })] }),
      });
      expect(page.querySelector('a')?.getAttribute('href')).toBe('#/reports/RPT000123?page=3');
      expect(page.querySelector('mark')?.textContent).toBe('volume');
    });

    it('Read aloud: the sentences alone, with no label and no citation numbers', () => {
      const answer = turn({
        blocks: [block({ citations: [1, 2] }), notice, block({ text: 'Second.' })],
      });
      const fixture = show(TurnComponent, { turn: answer });
      expect(fixture.componentInstance.spoken.split('\n')).toEqual([
        block().text,
        'Second.',
      ]);
      const reader = fixture.debugElement.query(By.directive(ReadAloudComponent));
      expect((reader.componentInstance as ReadAloudComponent).text).toBe(
        fixture.componentInstance.spoken,
      );
      // A turn with no released sentence has nothing to read.
      const none = show(TurnComponent, { turn: turn({ blocks: [notice] }) });
      expect(none.debugElement.query(By.directive(ReadAloudComponent))).toBeNull();
    });

    it('Copy: the label, the sentences with their numbers and the sources', fakeAsync(() => {
      let copied = '';
      let events = 0;
      spyOn(TestBed.inject(Clipboard), 'copy').and.callFake((value) => {
        copied = value;
        return true;
      });
      const fixture = show(TurnComponent, {
        turn: turn({ blocks: [block({ citations: [1, 2] }), notice] }),
      });
      fixture.componentInstance.copy.subscribe(() => (events += 1));
      parts('copy')[0].click();
      expect(copied.split('\n')).toEqual([
        turn().label,
        '',
        `${block().text} [1][2]`,
        '',
        'Sources',
        '[1] ZZRL: Volume recovery supports a higher multiple, Company report, 25 Sep 2025, page 3',
      ]);
      expect(events).toBe(1);
      // The word goes after a moment, so that the next copy says it again.
      fixture.detectChanges();
      expect(text('turn-status')).toBe('Copied');
      tick(3000);
      fixture.detectChanges();
      expect(text('turn-status')).toBe('');
    }));

    it('records no copy when the clipboard refuses', () => {
      spyOn(TestBed.inject(Clipboard), 'copy').and.returnValue(false);
      const fixture = show(TurnComponent, { turn: turn() });
      const copy = jasmine.createSpy();
      fixture.componentInstance.copy.subscribe(copy);
      parts('copy')[0].click();
      expect(copy).not.toHaveBeenCalled();
      fixture.detectChanges();
      expect(text('turn-problem')).toBe('The answer was not copied. Select the text and copy it.');
    });

    it('Thumbs-down: opens the reasons and gives the chosen one', async () => {
      const sent: FeedbackRequest[] = [];
      const fixture = show(TurnComponent, { turn: turn() });
      fixture.componentInstance.feedback.subscribe((item) => sent.push(item));
      parts('thumbs-down')[0].click();
      fixture.detectChanges();
      await fixture.whenStable();
      expect(sent).toEqual([]);
      // While the form is open the control says so, and not what was sent before.
      expect(parts('thumbs-down')[0].getAttribute('aria-expanded')).toBe('true');
      expect(parts('thumbs-down')[0].hasAttribute('aria-pressed')).toBeFalse();
      parts('cancel-feedback')[0].click();
      fixture.detectChanges();
      expect(parts('feedback-form')).toEqual([]);
      expect(document.activeElement).toBe(parts('thumbs-down')[0]);
      expect(sent).toEqual([]);
      parts('thumbs-down')[0].click();
      fixture.detectChanges();
      await fixture.whenStable();
      const select = parts('reason')[0] as HTMLSelectElement;
      const at = [...select.options].findIndex((option) => option.text === 'Wrong source');
      select.selectedIndex = at;
      select.dispatchEvent(new Event('change'));
      expect((parts('comment')[0] as HTMLTextAreaElement).maxLength).toBe(1000);
      parts('send-feedback')[0].click();
      fixture.detectChanges();
      expect(sent).toEqual([{ rating: 'down', reason: 'wrong_source', comment: null }]);
      expect(parts('feedback-form')).toEqual([]);
      expect(document.activeElement).toBe(parts('thumbs-down')[0]);
      expect(text('turn-status')).withContext('the server did not reply').toBe('');
      const reply = (given: Partial<ShownTurn>) => {
        fixture.componentRef.setInput('turn', { ...turn(), ...given });
        fixture.detectChanges();
      };
      // The server did not take it: nothing is pressed, and the form is back with its text.
      reply({ feedback: 'failed' });
      expect(text('turn-problem')).toBe('The feedback was not saved. Try again.');
      expect(parts('turn-problem')[0].getAttribute('role')).toBe('alert');
      expect(text('turn-status')).toBe('');
      await fixture.whenStable();
      expect((parts('reason')[0] as HTMLSelectElement).selectedIndex).toBe(at);
      parts('send-feedback')[0].click();
      reply({ feedback: 'sent', rating: 'down' });
      expect(text('turn-status')).toBe('Feedback sent');
      expect(text('turn-problem')).toBe('');
      expect(parts('thumbs-down')[0].getAttribute('aria-pressed')).toBe('true');
      // A second press takes the rating back.
      parts('thumbs-down')[0].click();
      reply({ feedback: 'sent', rating: null });
      expect(text('turn-status')).toBe('Feedback taken back');
      expect(parts('thumbs-down')[0].getAttribute('aria-pressed')).toBe('false');
      expect(sent.slice(1)).toEqual([sent[0], { rating: 'none' }]);
    });

    it('The time of a record: is in UTC', () => {
      show(TurnComponent, { turn: turn() });
      expect(text('saved')).toBe('Saved to the record · 26 Sep 2025, 09:15 UTC');
    });
  });

  it('aiaUtc gives the UTC day of a time and of a date with no time', () => {
    const pipe = new UtcPipe();
    expect(pipe.transform('2025-09-26T22:30:00Z')).toBe('26 Sep 2025');
    expect(pipe.transform('2025-09-26T00:10:00Z')).toBe('26 Sep 2025');
    expect(pipe.transform('2025-09-26')).toBe('26 Sep 2025');
    expect(pipe.transform(null)).toBe('');
  });

  describe('aia-sources', () => {
    it('A labelled sentence: the source of a stale number shows the current value', () => {
      const current = { rating_name: 'Rating 2', price_target: 38.5, currency: 'USD' };
      show(SourcesComponent, {
        sources: [source({ current: { ...current, as_of: '2025-10-02' } })],
      });
      expect(text('stated')).toBe(
        'Stated in the report: Rating 1, target USD 36.00, as of 25 Sep 2025',
      );
      expect(text('current')).toBe(
        'On the coverage list now: Rating 2, target USD 38.50, as of 2 Oct 2025',
      );
    });

    it('A source that is the summary of the whole report: the list says that nothing is marked', () => {
      show(SourcesComponent, { sources: [source(), source({ no: 2, whole_report: true })] });
      expect(parts('source-no').map((item) => item.classList.contains('whole'))).toEqual([
        false,
        true,
      ]);
      expect(text('whole-report')).toBe(
        'Summary of the whole report. No single passage is marked in the PDF.',
      );
      expect(parts('whole-report').length).toBe(1);
    });

    it('A report that cannot be opened: a fixed text in place of the link', () => {
      const newer_report = { document_id: 'RPT000124', published_at: '2025-09-26T06:00:00Z' };
      const closed = { document_id: 'RPT000501', can_open: false, newer_report };
      show(SourcesComponent, {
        sources: [
          source(closed),
          source({ no: 2, can_open: true }),
          source({ no: 3 }),
          source({ no: 4, ...closed }),
        ],
      });
      const [first, second] = parts('source-report');
      // One line for the report, also when the answer cites two of its passages. No reason
      // shows: the cause can be the restricted list.
      expect(parts('report-closed').length).toBe(1);
      expect(text('report-closed')).toBe(
        'This report cannot be opened. The passages above are the parts that the answer used.',
      );
      expect(first.querySelectorAll('[data-testid="source"]').length).toBe(2);
      expect(first.querySelector('[data-testid="open-report"]')).toBeNull();
      const newer = first.querySelector('[data-testid="newer-report"] a');
      expect(newer?.getAttribute('aria-label')).toMatch(/^Open the newer report than “.+”$/);
      expect(newer?.textContent).toBe('Open the newer report');
      expect(newer?.getAttribute('href')).toBe('#/reports/RPT000124');
      expect(second.querySelectorAll('[data-testid="open-report"]').length).toBe(2);
    });

    it('The sources of one report: one box with its title, and a row for each passage', fakeAsync(() => {
      const opened: Source[] = [];
      const second = source({
        no: 2,
        page_to: 4,
        newer_report: { document_id: 'RPT000200', published_at: '2025-10-02T08:00:00Z' },
      });
      const fact = source({
        no: 3,
        kind: 'fact',
        document_id: null,
        title: null,
        doc_kind: null,
        published_at: null,
        page_from: null,
        page_to: null,
        quote: null,
        analyst_name: null,
        stated: null,
        label: 'Coverage list, 25 Sep 2025',
      });
      const fixture = show(SourcesComponent, { sources: [source(), second, fact], active: 2 });
      document.body.append(page);
      fixture.componentInstance.openReport.subscribe((item) => opened.push(item));
      const [report, list] = parts('source-report');
      expect(report.querySelector('.title')?.textContent).toBe(source().title);
      expect(report.querySelector('.meta')?.textContent).toBe(
        'Company report · 25 Sep 2025 · Analyst A',
      );
      expect(report.querySelectorAll('[data-testid="source"]').length).toBe(2);
      expect(parts('stated').length).withContext('once for the report').toBe(1);
      expect(parts('source')[0].textContent).toContain('page 3');
      expect(parts('source')[1].textContent).toContain('pages 3 to 4');
      expect(list.textContent).toContain('Coverage list, 25 Sep 2025');
      expect(text('quote')).toBe(source().quote ?? '');
      expect(text('newer-report')).toBe(
        'A newer report was published on 2 Oct 2025. Open the newer report',
      );
      // A link: the browser can open it in a new tab. A plain click keeps the marked passage.
      const links = parts('open-report') as HTMLAnchorElement[];
      expect(links.map((link) => link.getAttribute('href'))).toEqual([
        '#/reports/RPT000123?page=3',
        '#/reports/RPT000123?page=3',
      ]);
      expect(links[1].getAttribute('aria-label')).toBe('Open the report of source 2');
      links[1].click();
      expect(opened).toEqual([second]);
      fixture.componentInstance.focusActive();
      tick();
      expect(document.activeElement).toBe(parts('source')[1]);
      page.remove();
    }));

    it('The number of a source: looks as in the answer, marks its sentences, and Escape leads back', () => {
      const chosen: (Source | null)[] = [];
      const left: Source[] = [];
      const second = source({ no: 2 });
      const fixture = show(SourcesComponent, { sources: [source(), second], active: 2 });
      fixture.componentInstance.choose.subscribe((item) => chosen.push(item));
      fixture.componentInstance.leave.subscribe((item) => left.push(item));
      const numbers = parts('source-no');
      expect(numbers.map((item) => item.getAttribute('aria-pressed'))).toEqual(['false', 'true']);
      expect(getComputedStyle(numbers[0]).borderRadius).toBe('50%');
      numbers[0].click();
      numbers[1].click();
      expect(chosen).withContext('the chosen number takes the choice away').toEqual([
        source(),
        null,
      ]);
      numbers[1].dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
      expect(left).toEqual([second]);
    });

    it('A quote: a table keeps its rows, and a quote that was cut ends with dots', () => {
      show(SourcesComponent, {
        sources: [
          source({ quote: 'Rating | Buy\nNet income | 548 | 590' }),
          source({ no: 2, quote: 'The main risks are' }),
        ],
      });
      expect(parts('quote').map((item) => item.textContent)).toEqual([
        'Rating: Buy\nNet income · 548 · 590…',
        'The main risks are…',
      ]);
      expect(getComputedStyle(parts('quote')[0]).whiteSpace).toBe('pre-line');
    });
  });

  it('aia-checks shows the five lines, and says what each check does', () => {
    const fixture = show(ChecksComponent, { checks });
    const rows = () => [...page.querySelectorAll('dl div')];
    const lines = () =>
      rows().map((row) => [...row.querySelectorAll('dt, dd:not(.about)')].map((part) => part.textContent));
    expect(lines()).toEqual([
      ['Attempt to change the rules', 'None found'],
      ['Personal-data check', 'Passed'],
      ['Restricted list', 'Clear'],
      ['Enough evidence', 'Passed'],
      ['Sentence and support checks', '4 of 5'],
    ]);
    expect(rows().map((row) => !!row.querySelector('dd.about')?.textContent)).toEqual(
      Array(5).fill(true),
    );
    expect(rows()[3].querySelector('.about')?.textContent).toBe(
      'Asks whether the passages that were found are enough for an answer.',
    );
    expect(checkSummary(checks)).toBe('Checks: 4 of 5 sentences passed and are shown.');
    const stopped = {
      ...checks,
      restricted_list: 'blocked' as const,
      evidence_gate: null,
      sentences: { released: 0, removed: 0 },
    };
    fixture.componentRef.setInput('checks', stopped);
    fixture.detectChanges();
    expect(lines().slice(2)).toEqual([
      ['Restricted list', 'Stopped'],
      ['Enough evidence', 'Not needed'],
      ['Sentence and support checks', 'Not needed'],
    ]);
    expect(rows()[3].querySelector('.about')?.textContent).toBe(
      'No passage was looked for, so there was nothing to check.',
    );
    // A check that stopped something is strong, and one that was not needed is quiet.
    expect(rows().map((row) => row.className)).toEqual(['', '', 'bad', 'idle', 'idle']);
    expect(checkSummary(stopped)).toBe('Checks: restricted list, stopped.');
    const gate = { passed: false, top_score: 1, kept: 0, dropped: 9 };
    expect(checkSummary({ ...stopped, restricted_list: 'clear', evidence_gate: gate })).toBe(
      'Checks: enough evidence, not passed.',
    );
    expect(checkSummary({ ...stopped, restricted_list: 'clear' })).toBe(
      'Checks: nothing was stopped.',
    );
  });

  it('aia-checks: passages that hold no answer are not enough evidence', () => {
    const empty = { ...checks, sentences: { released: 0, removed: 0 } };
    const fixture = show(ChecksComponent, { checks: empty, decline: askAllReports });
    const row = () => page.querySelectorAll('dl div')[3];
    expect(row().className).toBe('bad');
    expect(row().querySelector('dd')?.textContent).toBe('Not passed');
    expect(row().querySelector('.about')?.textContent).toBe(
      'Passages on the subject were found, but they do not hold an answer.',
    );
    expect(checkSummary(empty, askAllReports)).toBe('Checks: enough evidence, not passed.');
    // Sentences were written and removed: the passages were enough, and another check failed.
    fixture.componentRef.setInput('checks', { ...checks, sentences: { released: 0, removed: 2 } });
    fixture.detectChanges();
    expect(row().querySelector('dd')?.textContent).toBe('Passed');
  });

  it('aia-suggestions gives the chosen follow-up', () => {
    localStorage.setItem('aia.suggestions', 'on'); // the start value is off
    const picked: unknown[] = [];
    const fixture = show(SuggestionsComponent, { items: [suggestion] });
    fixture.componentInstance.pick.subscribe((item) => picked.push(item));
    page.querySelector('button')?.click();
    expect(picked).toEqual([suggestion]);
    localStorage.removeItem('aia.suggestions');
  });

  describe('aia-ask-box', () => {
    let asked: AskEvent[];
    let fixture: ComponentFixture<AskBoxComponent>;
    let area: HTMLTextAreaElement;

    beforeEach(async () => {
      asked = [];
      fixture = show(AskBoxComponent, { placeholder: 'Ask', starters: [starter] });
      fixture.componentInstance.ask.subscribe((item) => asked.push(item));
      area = parts('question')[0] as HTMLTextAreaElement;
      await fixture.whenStable();
    });

    it('The shape of a field and of a button: a square field, a small corner on a button', () => {
      const corner = (id: string) => getComputedStyle(parts(id)[0]).borderRadius;
      expect(corner('question')).toBe('0px');
      expect(corner('ask')).toBe('4px');
      expect(getComputedStyle(page.querySelector('.starters button')!).borderRadius).toBe('4px');
    });

    const type = (value: string) => {
      area.value = value;
      area.dispatchEvent(new Event('input'));
      fixture.detectChanges();
    };
    const press = (key: string, more: KeyboardEventInit = {}) => {
      const event = new KeyboardEvent('keydown', { key, cancelable: true, ...more });
      area.dispatchEvent(event);
      fixture.detectChanges();
      return event;
    };

    it('The microphone: the words join the question and are not sent', () => {
      type('Rating on ZZRL ');
      fixture.componentInstance.heard('and the target');
      fixture.detectChanges();
      expect(fixture.componentInstance.text).toBe('Rating on ZZRL and the target');
      expect(asked).toEqual([]);
      expect(document.activeElement).toBe(area);
      // Spoken words do not pass the length of a question.
      fixture.componentInstance.heard('x'.repeat(2500));
      expect(fixture.componentInstance.text.length).toBe(2000);
    });

    it('The focus leaves the box after a spoken question and on Escape, not after a typed one', () => {
      const main = document.body.appendChild(document.createElement('main'));
      main.tabIndex = -1;
      area.focus();
      type('What changed?');
      press('Enter');
      expect(document.activeElement).toBe(area);
      fixture.componentInstance.heard('rating on ZZRL');
      press('Enter');
      expect(document.activeElement).toBe(main);
      area.focus();
      press('Escape');
      expect(document.activeElement).toBe(main);
      expect(asked.length).toBe(2);
      main.remove();
    });

    it('counts the characters and asks on Enter, not on Shift+Enter', () => {
      expect(area.maxLength).toBe(2000);
      type(' What changed? ');
      expect(text('counter')).toBe('15 of 2,000 characters');
      expect(press('Enter', { shiftKey: true }).defaultPrevented).toBeFalse();
      expect(asked).toEqual([]);
      press('Enter');
      expect(asked).toEqual([{ text: 'What changed?' }]);
      press('Enter');
      expect(asked.length).toBe(1);
    });

    it('says why a text was cut and why Enter asks nothing', () => {
      const paste = (length: number) => {
        const clipboardData = new DataTransfer();
        clipboardData.setData('text', 'x'.repeat(length));
        area.dispatchEvent(new ClipboardEvent('paste', { clipboardData }));
        fixture.detectChanges();
        return text('box-note');
      };
      expect(paste(2000)).toBe('');
      expect(paste(2001)).toBe('The text was cut at 2,000 characters.');
      type('What changed?');
      expect(text('box-note')).toBe('');
      fixture.componentRef.setInput('busy', true);
      fixture.detectChanges();
      press('Enter');
      fixture.detectChanges();
      expect(text('box-note')).toBe('Wait until this answer ends, then ask.');
      expect(area.value).toBe('What changed?');
      fixture.componentRef.setInput('busy', false);
      fixture.detectChanges();
      expect(text('box-note')).toBe('');
    });

    it('gives the starter with its identifier', () => {
      parts('starters')[0].querySelector('button')?.click();
      expect(asked).toEqual([{ text: starter.text, suggestion_id: 'st_01' }]);
    });

    it('asks nothing while the server asked to wait, and shows a button that cannot be used', () => {
      fixture.componentRef.setInput('held', true);
      type('What changed?');
      press('Enter');
      parts('ask')[0].click();
      parts('starters')[0].querySelector('button')?.click();
      expect(asked).toEqual([]);
      expect(area.value).toBe('What changed?');
      const button = parts('ask')[0];
      expect(button.getAttribute('aria-disabled')).toBe('true');
      // Grey, not the colour of the firm: the button looks as it acts.
      const held = getComputedStyle(button).backgroundColor;
      fixture.componentRef.setInput('held', false);
      fixture.detectChanges();
      expect(button.getAttribute('aria-disabled')).toBe('false');
      expect(getComputedStyle(button).backgroundColor).not.toBe(held);
    });

    it('asks nothing while it is busy, and keeps the text', () => {
      fixture.componentRef.setInput('busy', true);
      type('What changed?');
      press('Enter');
      parts('ask')[0].click();
      parts('starters')[0].querySelector('button')?.click();
      expect(asked).toEqual([]);
      expect(area.value).toBe('What changed?');
      expect(parts('ask')[0].getAttribute('aria-disabled')).toBe('true');
      expect(parts('ask')[0].getAttribute('aria-busy')).toBe('true');
    });

    it('A question that the server refused goes back into the box, and not over a new one', () => {
      fixture.componentRef.setInput('returned', 'What changed?');
      fixture.detectChanges();
      expect(fixture.componentInstance.text).toBe('What changed?');
      fixture.componentRef.setInput('returned', '');
      fixture.componentInstance.text = 'A new one';
      fixture.componentRef.setInput('returned', 'What changed?');
      fixture.detectChanges();
      expect(fixture.componentInstance.text).toBe('A new one');
    });

    // Scenario: A company is chosen from the type-ahead (docs/specs/09-web-ui.md).
    it('The type-ahead: the company takes the place of every typed word that names it', () => {
      const rail = { company_key: 'ZZRL:XZZA', name: 'Sample Rail Co.', ticker: 'ZZRL' };
      const bank = { company_key: 'ZZBK:XZZA', name: 'Bank of Sample', ticker: 'ZZBK' };
      for (const [typed, company, result] of [
        ['what about Sample Ra', rail, 'what about Sample Rail Co. (ZZRL) '],
        ['what about sample rail co. (ZZ', rail, 'what about Sample Rail Co. (ZZRL) '],
        ['Sample Zinc Co. and Sam', rail, 'Sample Zinc Co. and Sample Rail Co. (ZZRL) '],
        ['the risks of Sam', bank, 'the risks of Bank of Sample (ZZBK) '],
        ['the risks of Bank of Sam', bank, 'the risks of Bank of Sample (ZZBK) '],
        // A mark at the end of the typed word stays after the name.
        ['what is the upside on ZZRL?', rail, 'what is the upside on Sample Rail Co. (ZZRL)? '],
      ] as const) {
        type(typed);
        fixture.componentInstance.take(company);
        expect(area.value).toBe(result);
      }
    });

    it('completes a company name with the arrow keys and Enter', fakeAsync(() => {
      const http = TestBed.inject(HttpTestingController);
      const company = { company_key: 'ZZRL:XZZA', name: 'Sample Rail Co.', ticker: 'ZZRL' };
      type('What is our target on Sam');
      tick(200);
      http.expectOne('/api/companies?q=Sam').flush({ items: [company] });
      fixture.detectChanges();
      expect(text('companies')).toBe('Sample Rail Co. ZZRL');
      press('ArrowDown');
      const chosen = page.querySelector('[role="option"][aria-selected="true"]');
      expect(area.getAttribute('aria-activedescendant')).toBe(chosen?.id ?? '');
      press('Enter');
      tick();
      expect(area.value).toBe('What is our target on Sample Rail Co. (ZZRL) ');
      expect(parts('companies')).toEqual([]);
      expect(asked).toEqual([]);

      type('a');
      tick(200);
      http.expectNone(() => true);
      // "ZZRL?": the mark at the end is not part of the name that is looked up.
      type('the upside on ZZRL?');
      tick(200);
      http.expectOne('/api/companies?q=ZZRL').flush({ items: [company] });
      type('Sa');
      tick(200);
      http.expectOne('/api/companies?q=Sa').flush(null, { status: 500, statusText: 'Error' });
      type('Sam');
      tick(200);
      http.expectOne('/api/companies?q=Sam').flush({ items: [company] });
      fixture.detectChanges();
      press('Escape');
      expect(parts('companies')).toEqual([]);
    }));
  });
});
