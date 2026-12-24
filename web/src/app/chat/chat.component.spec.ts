import { BreakpointObserver } from '@angular/cdk/layout';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ANIMATION_MODULE_TYPE } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { FormsModule } from '@angular/forms';
import { MatSidenavModule } from '@angular/material/sidenav';
import { MatSlideToggleModule } from '@angular/material/slide-toggle';
import { ActivatedRoute, convertToParamMap, Router } from '@angular/router';
import { BehaviorSubject, Subject } from 'rxjs';

import { StreamEvent, Turn } from '../core/api.types';
import { SessionService } from '../core/session.service';
import { TurnStreamService } from '../core/turn-stream.service';
import { AnswerModule } from '../shared/answer/answer.module';
import {
  askAllReports,
  conversation,
  CONVERSATION_ID,
  eventsOf,
  QUESTION,
  session,
  starter,
  turn,
  TURN_ID,
} from '../shared/answer/samples';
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
      imports: [FormsModule, MatSidenavModule, MatSlideToggleModule, AnswerModule],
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
  });

  /** After the timers of the screen and of the library: the focus is where it goes. */
  async function settle(): Promise<void> {
    fixture.detectChanges();
    await new Promise((resolve) => setTimeout(resolve));
    await fixture.whenStable();
    fixture.detectChanges();
  }

  /** Opens the screen. `turns`: the conversation of the address, oldest turn first. */
  async function show(turns?: Turn[]): Promise<void> {
    if (turns) query.next(convertToParamMap({ conversation: CONVERSATION_ID }));
    fixture = TestBed.createComponent(ChatComponent);
    page = fixture.nativeElement;
    await settle();
    http.expectOne('/api/starters?screen=ask').flush({ items: [starter] });
    http.expectOne('/api/conversations').flush({ items: [conversation] });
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

  it('A decline in the chat view: the panel says that no report was read', async () => {
    const declined = second({
      status: 'declined',
      blocks: [],
      sources: [],
      source_line: null,
      decline: askAllReports,
    });
    await show([turn(), declined]);
    expect(parts('decline').length).toBe(1);
    expect(parts('turn-panel').map((control) => control.textContent?.trim())).toEqual([
      'Sources and checks',
      'Checks on this turn',
    ]);
    expect(text('no-sources')).toBe('No report was read for this question.');
    expect(parts('source')).toEqual([]);
    expect(parts('checks').length).toBe(1);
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
    card.click();
    await settle();
    const sent = await accept(TURN_ID);
    expect(sent).toEqual(
      jasmine.objectContaining({ question: starter.text, suggestion_id: starter.suggestion_id }),
    );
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

  it('The Motion switch: stops the blink of the large mark, and the browser keeps the choice', async () => {
    await show();
    const mark = page.querySelector('.large')!;
    const motion = page.querySelector<HTMLElement>('mat-slide-toggle [role="switch"]')!;
    expect(mark.classList).toContain('mark-blink');
    expect(motion.getAttribute('aria-checked')).toBe('true');
    motion.click();
    await settle();
    expect(mark.classList).not.toContain('mark-blink');
    expect(motion.getAttribute('aria-checked')).toBe('false');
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
