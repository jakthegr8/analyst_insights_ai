import { BreakpointObserver } from '@angular/cdk/layout';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ANIMATION_MODULE_TYPE } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { FormsModule } from '@angular/forms';
import { MatSidenavModule } from '@angular/material/sidenav';
import { ActivatedRoute, convertToParamMap, Router } from '@angular/router';
import { BehaviorSubject, Subject } from 'rxjs';

import { Brief, StreamEvent, Turn } from '../core/api.types';
import { SessionService } from '../core/session.service';
import { TurnStreamService } from '../core/turn-stream.service';
import { AnswerModule } from '../shared/answer/answer.module';
import {
  askAllReports,
  brief,
  checks,
  conversation,
  CONVERSATION_ID,
  eventsOf,
  QUESTION,
  session,
  source,
  starter,
  turn,
  TURN_ID,
} from '../shared/answer/samples';
import { HIT } from '../shared/report-viewer/sample-replies';
import { ChatComponent } from './chat.component';

const SECOND_ID = '1c7a2d2f-3b1b-4d68-8e69-2a7a4a1d3b22';
const SECOND_QUESTION = 'Which risks does the report list?';

describe('ChatComponent', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<ChatComponent>;
  let page: HTMLElement;
  let stream: Subject<StreamEvent>;
  let query: BehaviorSubject<ReturnType<typeof convertToParamMap>>;
  /** The window is too narrow for the panel beside the thread. */
  let narrow: BehaviorSubject<{ matches: boolean }>;

  const parts = (id: string) => [
    ...page.querySelectorAll<HTMLElement>(`[data-testid="${id}"]`),
  ];
  const text = (id: string) => parts(id)[0]?.textContent?.replace(/\s+/g, ' ').trim();
  const panel = () => page.querySelector<HTMLElement>('#aia-panel')!;
  const panelOpen = () => panel().classList.contains('mat-drawer-opened');
  const kept = (name: string) => localStorage.getItem(`aia.chat.${name}`);

  beforeEach(() => {
    query = new BehaviorSubject(convertToParamMap({}));
    narrow = new BehaviorSubject<{ matches: boolean }>({ matches: false });
    TestBed.configureTestingModule({
      declarations: [ChatComponent],
      imports: [FormsModule, MatSidenavModule, AnswerModule],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: ANIMATION_MODULE_TYPE, useValue: 'NoopAnimations' },
        { provide: ActivatedRoute, useValue: { queryParamMap: query } },
        { provide: BreakpointObserver, useValue: { observe: () => narrow } },
        { provide: TurnStreamService, useValue: { open: () => (stream = new Subject()) } },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    spyOn(TestBed.inject(Router), 'navigate').and.resolveTo(true);
    TestBed.inject(SessionService).load().subscribe();
    http.expectOne('/api/session').flush(session);
  });

  afterEach(() => {
    http.match(({ url }) => url === '/api/companies'); // the type-ahead has its own tests
    http.verify();
    localStorage.clear();
    // A source that a test opened leaves its place in the history: the next test starts clean.
    history.replaceState(null, '');
    fixture?.destroy(); // the title of the tab goes back
  });

  /** After the timers of the screen and of the library: the focus is where it goes. */
  async function settle(): Promise<void> {
    fixture.detectChanges();
    await new Promise((resolve) => setTimeout(resolve));
    await fixture.whenStable();
    fixture.detectChanges();
  }

  /**
   * Opens the screen. `turns`: the conversation of the address, oldest turn first. `reply`: the
   * brief of the server. `null`: the call fails.
   */
  async function show(turns?: Turn[], reply: Brief | null = brief): Promise<void> {
    if (turns) query.next(convertToParamMap({ conversation: CONVERSATION_ID }));
    fixture = TestBed.createComponent(ChatComponent);
    page = fixture.nativeElement;
    await settle();
    http.expectOne('/api/starters?screen=ask').flush({ items: [starter] });
    http.expectOne('/api/conversations').flush({ items: [conversation] });
    http
      .expectOne('/api/brief')
      .flush(reply, reply ? {} : { status: 500, statusText: 'Internal Server Error' });
    if (turns) http.expectOne(`/api/conversations/${CONVERSATION_ID}`).flush({ turns });
    await settle();
  }

  async function ask(question: string): Promise<void> {
    const area = parts('question')[0] as HTMLTextAreaElement;
    area.value = question;
    area.dispatchEvent(new Event('input'));
    parts('ask')[0].click();
    await settle();
  }

  /** Replies to `createTurn` and gives the body that was sent. */
  async function accept(turnId: string): Promise<{ conversation_id: string | null }> {
    const call = http.expectOne('/api/turns');
    call.flush(
      { turn_id: turnId, conversation_id: CONVERSATION_ID },
      { status: 202, statusText: 'Accepted' },
    );
    await settle();
    return call.request.body;
  }

  async function end(ended: Turn): Promise<void> {
    eventsOf(ended).forEach((event) => stream.next(event));
    stream.complete();
    http.expectOne('/api/conversations').flush({ items: [conversation] });
    await settle();
  }

  const second = (given: Partial<Turn> = {}) =>
    turn({ turn_id: SECOND_ID, question: SECOND_QUESTION, ...given });

  it('The switch of the sources is there only for an account with notes', async () => {
    await show();
    expect(parts('answer-from').length).toBe(0);
    expect(text('scope')).toContain('Scope: all');
    fixture.destroy();
    TestBed.inject(SessionService).load().subscribe();
    http
      .expectOne('/api/session')
      .flush({ ...session, user: { ...session.user, notes: 'own' } });
    await show();
    await settle();
    const choice = parts('sources-of-answer')[0] as unknown as HTMLSelectElement;
    expect(choice.value).toBe('reports');
    // The choice says it: no second line beside it.
    expect(parts('scope').length).toBe(0);
    choice.value = 'both';
    choice.dispatchEvent(new Event('change'));
    fixture.detectChanges();
    expect(text('empty')).toContain('your notes and published reports');
  });

  it('A thread in the chat view: the answer shows under its question, at the end', async () => {
    await show();
    expect(parts('empty').length).toBe(1);
    await ask(QUESTION);
    await accept(TURN_ID);
    await end(turn());
    await ask(SECOND_QUESTION);
    expect((await accept(SECOND_ID)).conversation_id).toBe(CONVERSATION_ID);
    stream.next({ event: 'status', data: { step: 'searching' } });
    await settle();

    expect(parts('empty')).toEqual([]);
    expect(text('title')).toBe(QUESTION);
    expect(document.title).withContext('the tab of the browser').toBe(`${QUESTION} · Analyst Insights AI`);
    expect(parts('asked').map((asked) => asked.textContent?.trim())).toEqual([
      QUESTION,
      SECOND_QUESTION,
    ]);
    const turns = parts('turn');
    expect(turns[0].querySelector('[data-testid="block"]')).not.toBeNull();
    expect(turns[1].querySelector('[data-testid="status"]')?.textContent).toContain('Searching');
    // The panel shows the turn that the user asked last.
    expect(panelOpen()).toBeTrue();
    expect(text('panel-for')).toBe(`For the answer to “${SECOND_QUESTION}”`);
    await end(second());
    expect(parts('source').length).toBe(1);
    expect(parts('checks').length).toBe(1);
    expect(parts('suggestions').length).withContext('under the newest turn only').toBe(1);
  });

  it('A decline in the chat view: the panel says why it lists no source', async () => {
    const declined = second({
      status: 'declined',
      blocks: [],
      sources: [],
      source_line: null,
      decline: askAllReports,
      checks: { ...checks, evidence_gate: null },
    });
    await show([turn(), declined]);
    expect(parts('decline').length).toBe(1);
    expect(parts('turn-panel').map((control) => control.textContent?.trim())).toEqual([
      'Sources and checks',
      'Checks on this turn',
    ]);
    expect(text('panel-for')).toBe(`For the question “${SECOND_QUESTION}”`);
    expect(text('no-sources')).toBe('No report was read for this question.');
    expect(parts('source')).toEqual([]);
    expect(parts('checks').length).toBe(1);
    // After a search that found too little, the panel does not say that nothing was read.
    const gate = { passed: false, top_score: 1.3, kept: 0, dropped: 46 };
    fixture.componentInstance.talk.turns = [
      { ...declined, checks: { ...checks, evidence_gate: gate } },
      turn(),
    ];
    await settle();
    expect(text('no-sources')).toBe(
      'The reports were searched. Too little evidence was found, so no source is listed.',
    );
    expect(text('checks-summary')).toBe('Checks: enough evidence, not passed.');
  });

  it('A list of reports in the chat view: the panel does not say that too little was found', async () => {
    await show([turn()]);
    // The search for a sector sets the gate, and a list from the catalogue has none.
    for (const evidence_gate of [checks.evidence_gate, null]) {
      fixture.componentInstance.talk.turns = [
        turn({ blocks: [HIT], sources: [], checks: { ...checks, evidence_gate } }),
      ];
      await settle();
      expect(text('no-sources')).toBe(
        'The answer lists the reports themselves, so no source is listed.',
      );
    }
  });

  it('A citation in the chat view: the panel opens for its turn, and the source has the focus', async () => {
    localStorage.setItem('aia.chat.panel', 'closed');
    await show([turn(), second({ sources: [] })]);
    expect(panelOpen()).toBeFalse();
    parts('citation')[0].click();
    await settle();
    expect(panelOpen()).toBeTrue();
    expect(text('panel-for')).toBe(`For the answer to “${QUESTION}”`);
    const active = page.querySelector<HTMLElement>('.source.active');
    expect(active?.getAttribute('aria-current')).toBe('true');
    expect(document.activeElement).toBe(active);
    // The first turn cites the source, the second turn has no source.
    expect(page.querySelectorAll('.block.cited').length).toBe(1);
    // Escape leads back to the number in the thread, and a closed panel leaves no mark.
    active?.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    expect(document.activeElement).toBe(parts('citation')[0]);
    parts('panel-toggle')[0].click();
    await settle();
    expect(panelOpen()).toBeFalse();
    expect(page.querySelectorAll('.block.cited').length).toBe(0);
  });

  it('The question box of the chat view: the scope control and the Ask button are in the box', async () => {
    await show();
    const box = parts('question')[0].closest('form');
    const [scope] = parts('scope');
    const [button] = parts('ask');
    expect(box?.contains(scope)).toBeTrue();
    expect(box?.contains(button)).toBeTrue();
    expect(scope.compareDocumentPosition(button) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(parts('question')[0].closest('aia-ask-box')?.classList).toContain('composer');
    // One scope and no other to choose: a line, not a control.
    expect(text('scope')).toBe('Scope: all 208 reports that you can read');
    expect(scope.querySelector('button')).toBeNull();
    // An empty screen: the user can type at once.
    expect(document.activeElement).toBe(parts('question')[0]);
  });

  it('A question on one report: the scope and the title name the report by its title', async () => {
    const scope = { document_id: 'RPT000123' };
    await show([turn({ scope }), second({ scope, question: null, action: 'summary_short' })]);
    const name = source().title;
    expect(text('title')).toBe(`${name}: ${QUESTION}`);
    expect(parts('asked').map((asked) => asked.textContent?.trim())).toEqual([
      QUESTION,
      `Summary of the report ${name}`,
    ]);
    const buttons = [...parts('scope')[0].querySelectorAll('button')];
    expect(buttons.map((button) => button.textContent?.replace(/\s+/g, ' ').trim())).toEqual([
      'All reports · 208',
      `This report · ${name}`,
    ]);
    expect(buttons.map((button) => button.getAttribute('aria-pressed'))).toEqual(['false', 'true']);
    expect(buttons[1].getAttribute('title')).toBe('RPT000123');
  });

  it('The panel of the chat view: one line gives the result of the checks, and Help explains', async () => {
    await show([turn()]);
    expect(parts('panel')[0].tabIndex).withContext('the keyboard can scroll it').toBe(0);
    expect(text('checks-summary')).toBe('Checks: 4 of 5 sentences passed and are shown.');
    parts('checks-summary')[0].click();
    expect(document.activeElement).toBe(page.querySelector('aia-checks'));
    const help = parts('help-toggle')[0];
    expect(help.getAttribute('aria-expanded')).toBe('false');
    expect(parts('help')[0].hidden).toBeTrue();
    help.click();
    await settle();
    expect(help.getAttribute('aria-expanded')).toBe('true');
    expect(help.getAttribute('aria-controls')).toBe(parts('help')[0].id);
    expect(text('help')).toContain('The number after a sentence is its source.');
    const [passage, whole] = Array.from(parts('help-numbers')[0].querySelectorAll('li'));
    expect(passage.textContent).toContain('White: a passage of a report');
    expect(whole.textContent).toContain('Grey: the summary of the whole report');
    const grey = (row: Element) => row.querySelector('.citation')!.classList.contains('whole');
    expect([grey(passage), grey(whole)]).toEqual([false, true]);
  });

  it('The empty screen: "What can I ask?" shows the help, and its switch turns the keys off', async () => {
    await show();
    const open = parts('first-help')[0];
    expect(parts('help')[0].hidden).toBeTrue();
    open.click();
    await settle();
    expect(open.getAttribute('aria-expanded')).toBe('true');
    expect(parts('help')[0].hidden).toBeFalse();
    expect(text('help')).toContain('What to ask.');
    parts('single-keys')[0].click();
    expect(localStorage.getItem('aia.keys')).toBe('off');
  });

  it('The panel closes and opens: the toggle keeps its names, and the browser keeps the state', async () => {
    await show([turn(), second()]);
    let toggle = parts('panel-toggle');
    expect(toggle.length).toBe(1);
    expect(toggle[0].getAttribute('aria-label')).toBe('Hide the sources and checks');
    expect(toggle[0].getAttribute('aria-expanded')).toBe('true');
    expect(toggle[0].getAttribute('aria-controls')).toBe(panel().id);

    toggle[0].click();
    await settle();
    expect(panelOpen()).toBeFalse();
    expect(kept('panel')).toBe('closed');
    toggle = parts('panel-toggle');
    expect(toggle.length).toBe(1);
    expect(toggle[0].getAttribute('aria-label')).toBe('Show the sources and checks');
    expect(toggle[0].getAttribute('aria-expanded')).toBe('false');
    expect(document.activeElement).toBe(toggle[0]);

    // The control of a turn opens the panel for that turn, and closes it again.
    const [first, last] = parts('turn-panel');
    first.click();
    await settle();
    expect(panelOpen()).toBeTrue();
    expect(kept('panel')).toBe('open');
    expect(text('panel-for')).toContain(QUESTION);
    expect(first.getAttribute('aria-expanded')).toBe('true');
    expect(last.getAttribute('aria-expanded')).toBe('false');
    expect(first.getAttribute('aria-controls')).toBe(panel().id);
    first.click();
    await settle();
    expect(panelOpen()).toBeFalse();
    expect(document.activeElement).withContext('back on the control that opened it').toBe(first);
  });

  it('An earlier conversation in the chat view: its turns show, oldest first, and no model runs', async () => {
    await show([turn(), second()]);
    expect(parts('asked').map((asked) => asked.textContent?.trim())).toEqual([
      QUESTION,
      SECOND_QUESTION,
    ]);
    http.expectNone('/api/turns');
    await ask('A third question');
    expect((await accept('t3')).conversation_id).toBe(CONVERSATION_ID);
    stream.complete();
    http.expectOne('/api/conversations').flush({ items: [conversation] });
  });

  it('says that an earlier conversation loads, in the place of the empty screen', async () => {
    query.next(convertToParamMap({ conversation: CONVERSATION_ID }));
    fixture = TestBed.createComponent(ChatComponent);
    page = fixture.nativeElement;
    await settle();
    http.expectOne('/api/starters?screen=ask').flush({ items: [starter] });
    http.expectOne('/api/conversations').flush({ items: [conversation] });
    http.expectOne('/api/brief').flush(brief);
    await settle();
    expect(text('conversation-loading')).toBe('Loading the conversation…');
    expect(parts('empty')).toEqual([]);

    http.expectOne(`/api/conversations/${CONVERSATION_ID}`).flush({ turns: [turn()] });
    await settle();
    expect(parts('conversation-loading')).toEqual([]);
    expect(parts('asked').length).toBe(1);
  });

  it('A new conversation in the chat view: the empty screen shows, with the focus in the question box', async () => {
    await show([turn()]);
    expect(parts('asked').length).toBe(1);
    // "New conversation" of the side bar is a link to `#/chat`.
    query.next(convertToParamMap({}));
    await settle();
    expect(parts('asked')).toEqual([]);
    expect(parts('empty').length).toBe(1);
    expect(panelOpen()).toBeFalse();
    expect(document.activeElement).toBe(parts('question')[0]);
    expect(document.title).withContext('the tab of the browser').toBe('Ask · Analyst Insights AI');
    await ask(QUESTION);
    expect((await accept(TURN_ID)).conversation_id).toBeNull();
    stream.complete();
    http.expectOne('/api/conversations').flush({ items: [conversation] });
  });

  it('A starter question in the chat view: it is asked with its suggestion', async () => {
    await show();
    expect(page.querySelector('h1')?.textContent).toBe('Ask the research');
    const card = parts('starters')[0].querySelector('button')!;
    expect(card.textContent).toContain(starter.text);
    card.focus();
    card.click();
    await settle();
    // The button of the starter leaves the screen: the focus does not fall on the page body.
    expect(document.activeElement).toBe(parts('question')[0]);
    const sent = await accept(TURN_ID);
    expect(sent).toEqual(
      jasmine.objectContaining({ question: starter.text, suggestion_id: starter.suggestion_id }),
    );
    stream.complete();
    http.expectOne('/api/conversations').flush({ items: [conversation] });
  });

  it('The brief on the empty ask screen: is read when the chat screen opens, and shows under the starters', async () => {
    await show();
    expect(text('brief')).toContain('Latest on my names');
    expect(parts('brief-item').map((item) => item.querySelector('p')?.textContent)).toEqual(
      brief.items.map((item) => item.text.replace(/(\d+) (\w{3}) (\d{4})/, '$1\u00a0$2\u00a0$3')),
    );
    expect(parts('starters')[0].compareDocumentPosition(parts('brief')[0])).toBe(
      Node.DOCUMENT_POSITION_FOLLOWING,
    );
  });

  it('A question of the brief: is asked as a starter question is, in the chat view', async () => {
    await show();
    const chip = parts('brief-question')[0];
    chip.focus();
    chip.click();
    await settle();
    // The chip leaves the screen: the focus does not fall on the page body.
    expect(document.activeElement).toBe(parts('question')[0]);
    const sent = await accept(TURN_ID);
    expect(sent).toEqual(
      jasmine.objectContaining({
        origin: 'ask',
        conversation_id: null,
        question: brief.items[0].question,
        suggestion_id: undefined,
      }),
    );
    expect(text('asked')).toBe(brief.items[0].question ?? '');
    stream.complete();
    http.expectOne('/api/conversations').flush({ items: [conversation] });
  });

  it('The brief gives way to an answer: no panel while the chat screen shows a turn', async () => {
    await show([turn()]);
    expect(parts('asked').length).toBe(1);
    expect(parts('brief')).toEqual([]);
    // "New conversation" of the side bar is a link to `#/chat`.
    query.next(convertToParamMap({}));
    await settle();
    expect(parts('brief').length).toBe(1);
    http.expectNone('/api/brief'); // the brief was read once, when the screen opened
  });

  it('The brief cannot be loaded: the panel says so, and the rest of the chat screen works', async () => {
    await show(undefined, null);
    expect(text('brief-failed')).toBe('The brief could not be loaded.');
    expect(parts('brief-item')).toEqual([]);
    expect(parts('load-failed')).toEqual([]);
    expect(parts('starters')[0].textContent).toContain(starter.text);
    await ask(QUESTION);
    await accept(TURN_ID);
    expect(text('asked')).toBe(QUESTION);
    stream.complete();
    http.expectOne('/api/conversations').flush({ items: [conversation] });
  });

  it('The mark turns while a request runs: the mark beside the answer, until the turn ended', async () => {
    await show();
    await ask(QUESTION);
    await accept(TURN_ID);
    const mark = () => page.querySelector('.avatar svg')!;
    expect(mark().classList).toContain('mark-work');
    await end(turn());
    expect(mark().classList).not.toContain('mark-work');
  });

  it('A running turn is stopped: the mark rests, and the next question can go out', async () => {
    await show();
    await ask(QUESTION);
    await accept(TURN_ID);
    stream.next({ event: 'status', data: { step: 'searching' } });
    await settle();
    parts('stop')[0].click();
    http.expectOne('/api/conversations').flush({ items: [conversation] });
    await settle();
    expect(text('stopped')).toContain('Stopped before an answer was written.');
    expect(page.querySelector('.avatar svg')!.classList).not.toContain('mark-work');
    expect(parts('ask')[0].getAttribute('aria-busy')).toBe('false');
    expect(stream.observed).withContext('the stream is read no more').toBeFalse();
  });

  it('The Motion switch: stops the blink of the large mark, and the browser keeps the choice', async () => {
    await show();
    const mark = page.querySelector('.large')!;
    // A native checkbox with the look of the switch "Suggestions": a square knob, not a pill.
    const motion = parts('motion')[0] as HTMLInputElement;
    expect([motion.type, motion.getAttribute('role')]).toEqual(['checkbox', 'switch']);
    expect(motion.closest('label')?.textContent?.trim()).toBe('Motion');
    expect(motion.closest('label')?.classList).toContain('aia-switch');
    expect(mark.classList).toContain('mark-blink');
    expect(motion.checked).toBeTrue();
    motion.click();
    await settle();
    expect(mark.classList).not.toContain('mark-blink');
    expect(motion.checked).toBeFalse();
    expect(kept('motion')).toBe('off');
  });

  it('lays the panel over the thread on a narrow window, closed at the start', async () => {
    narrow.next({ matches: true });
    await show([turn()]);
    expect(panel().classList).toContain('mat-drawer-over');
    expect(panelOpen()).toBeFalse();
    parts('panel-toggle')[0].click();
    await settle();
    expect(panelOpen()).toBeTrue();
    expect(document.activeElement).toBe(parts('panel-toggle')[0]);
    expect(kept('panel')).withContext('the choice of the wide window stays').toBeNull();
  });
});
