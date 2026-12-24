import { Clipboard } from '@angular/cdk/clipboard';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { Type } from '@angular/core';
import { ComponentFixture, fakeAsync, TestBed, tick } from '@angular/core/testing';

import { Block, FeedbackRequest, Source } from '../../core/api.types';
import { AnswerModule } from './answer.module';
import { AskBoxComponent, AskEvent } from './ask-box.component';
import { ChecksComponent } from './checks.component';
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
      expect(text('label')).toBe(turn().label);
      expect(text('source-line')).toBe('From 1 report of the firm.');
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
    });

    it('A view tag is chosen: gives the first source of its sentence', () => {
      const chosen: Source[] = [];
      const second = source({ no: 2 });
      const blocks = [
        block({ citations: [2, 1] }),
        block({ seq: 3, text: 'A sentence with no source.', citations: [], view: 'management' }),
      ];
      const fixture = show(TurnComponent, { turn: turn({ blocks, sources: [source(), second] }) });
      fixture.componentInstance.openSource.subscribe((item) => chosen.push(item));
      const tags = parts('view');
      expect(tags.map((item) => item.tagName)).toEqual(['BUTTON', 'SPAN']);
      expect(tags[0].getAttribute('aria-label')).toBe('Firm view: show source 2');
      expect(tags.map((item) => item.textContent?.trim())).toEqual(['Firm view', 'Management view']);
      tags[0].click();
      tags[1].click();
      expect(chosen).toEqual([second]);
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
    });

    it('The stream fails: shows the fixed text', () => {
      show(TurnComponent, { turn: turn({ status: 'failed', record_saved_at: null }) });
      expect(text('failed')).toBe('The assistant cannot answer at the moment.');
      expect(parts('thumbs-up')).toEqual([]);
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

    it('Copy: the label, the sentences with their numbers and the sources', () => {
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
    });

    it('records no copy when the clipboard refuses', () => {
      spyOn(TestBed.inject(Clipboard), 'copy').and.returnValue(false);
      const fixture = show(TurnComponent, { turn: turn() });
      const copy = jasmine.createSpy();
      fixture.componentInstance.copy.subscribe(copy);
      parts('copy')[0].click();
      expect(copy).not.toHaveBeenCalled();
    });

    it('Thumbs-down: opens the reasons and gives the chosen one', async () => {
      const sent: FeedbackRequest[] = [];
      const fixture = show(TurnComponent, { turn: turn() });
      fixture.componentInstance.feedback.subscribe((item) => sent.push(item));
      parts('thumbs-down')[0].click();
      fixture.detectChanges();
      await fixture.whenStable();
      expect(sent).toEqual([]);
      const select = parts('reason')[0] as HTMLSelectElement;
      const at = [...select.options].findIndex((option) => option.text === 'Wrong source');
      select.selectedIndex = at;
      select.dispatchEvent(new Event('change'));
      expect((parts('comment')[0] as HTMLTextAreaElement).maxLength).toBe(1000);
      parts('send-feedback')[0].click();
      fixture.detectChanges();
      expect(sent).toEqual([{ rating: 'down', reason: 'wrong_source', comment: null }]);
      expect(parts('feedback-form')).toEqual([]);
      parts('thumbs-up')[0].click();
      expect(sent[1]).toEqual({ rating: 'up' });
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

    it('A report that cannot be opened: a fixed text in place of the button', () => {
      const newer_report = { document_id: 'RPT000124', published_at: '2025-09-26T06:00:00Z' };
      show(SourcesComponent, {
        sources: [
          source({ can_open: false, newer_report }),
          source({ no: 2, can_open: true }),
          source({ no: 3 }),
        ],
      });
      const [closed, open, leftOut] = parts('source');
      expect(text('report-closed')).toBe('This report is not available.');
      expect(parts('report-closed').length).toBe(1);
      expect(closed.querySelector('button')).toBeNull();
      expect(closed.querySelector('[data-testid="newer-report"] a')).not.toBeNull();
      for (const item of [open, leftOut]) {
        expect(item.querySelector('[data-testid="open-report"]')).not.toBeNull();
      }
    });

    it('shows the quote, the pages, the newer report and the active source', fakeAsync(() => {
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
      expect(parts('source')[0].textContent).toContain('page 3');
      expect(parts('source')[1].textContent).toContain('pages 3 to 4');
      expect(parts('source')[2].textContent).toContain('Coverage list, 25 Sep 2025');
      expect(text('quote')).toBe(source().quote ?? '');
      expect(text('newer-report')).toBe('A newer report was published on 2 Oct 2025');
      expect(parts('open-report').length).toBe(2);
      parts('open-report')[1].click();
      expect(opened).toEqual([second]);
      fixture.componentInstance.focusActive();
      tick();
      expect(document.activeElement).toBe(parts('source')[1]);
      page.remove();
    }));
  });

  it('aia-checks shows the five lines', () => {
    const fixture = show(ChecksComponent, { checks });
    const lines = () =>
      [...page.querySelectorAll('dl div')].map((line) => line.textContent?.trim());
    expect(lines()).toEqual([
      'Prompt attack checkPassed',
      'Personal-data checkPassed',
      'Restricted listClear',
      'Evidence gatePassed',
      'Sentence and support checks4 of 5',
    ]);
    fixture.componentRef.setInput('checks', {
      ...checks,
      restricted_list: 'blocked',
      evidence_gate: null,
      sentences: { released: 0, removed: 0 },
    });
    fixture.detectChanges();
    expect(lines().slice(2)).toEqual([
      'Restricted listStopped',
      'Evidence gateNot run',
      'Sentence and support checksNot run',
    ]);
  });

  it('aia-suggestions gives the chosen follow-up', () => {
    const picked: unknown[] = [];
    const fixture = show(SuggestionsComponent, { items: [suggestion] });
    fixture.componentInstance.pick.subscribe((item) => picked.push(item));
    page.querySelector('button')?.click();
    expect(picked).toEqual([suggestion]);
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

    it('gives the starter with its identifier', () => {
      parts('starters')[0].querySelector('button')?.click();
      expect(asked).toEqual([{ text: starter.text, suggestion_id: 'st_01' }]);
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
