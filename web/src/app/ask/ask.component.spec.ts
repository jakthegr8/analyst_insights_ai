import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, convertToParamMap, Router } from '@angular/router';
import { BehaviorSubject, Subject } from 'rxjs';

import { Brief, StreamEvent, Turn } from '../core/api.types';
import { DeleteConversationModule } from '../core/delete-conversation.component';
import { SessionService } from '../core/session.service';
import { TurnStreamService } from '../core/turn-stream.service';
import { AnswerModule } from '../shared/answer/answer.module';
import {
  askAllReports,
  block,
  brief,
  clarify,
  conversation,
  CONVERSATION_ID,
  eventsOf,
  QUESTION,
  session,
  source,
  starter,
  suggestion,
  turn,
  TURN_ID,
} from '../shared/answer/samples';
import { AskComponent } from './ask.component';

const SECOND_ID = '1c7a2d2f-3b1b-4d68-8e69-2a7a4a1d3b22';

describe('AskComponent', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<AskComponent>;
  let page: HTMLElement;
  let stream: Subject<StreamEvent>;
  let query: BehaviorSubject<ReturnType<typeof convertToParamMap>>;
  let went: jasmine.Spy;

  const parts = (id: string) => [
    ...page.querySelectorAll<HTMLElement>(`[data-testid="${id}"]`),
  ];
  const text = (id: string) => parts(id)[0]?.textContent?.replace(/\s+/g, ' ').trim();

  beforeEach(() => {
    // The user turned the follow-ups on: a question then holds no `suggestions` field.
    localStorage.setItem('aia.suggestions', 'on');
    query = new BehaviorSubject(convertToParamMap({}));
    TestBed.configureTestingModule({
      declarations: [AskComponent],
      imports: [FormsModule, AnswerModule, DeleteConversationModule],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: ActivatedRoute, useValue: { queryParamMap: query } },
        { provide: TurnStreamService, useValue: { open: () => (stream = new Subject()) } },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    went = spyOn(TestBed.inject(Router), 'navigate').and.resolveTo(true);
    TestBed.inject(SessionService).load().subscribe();
    http.expectOne('/api/session').flush(session);
  });

  afterEach(() => {
    localStorage.removeItem('aia.suggestions');
    // A source that a test opened leaves its place in the history: the next test starts clean.
    history.replaceState(null, '');
    http.match(({ url }) => url === '/api/companies'); // the type-ahead has its own tests
    http.verify();
  });

  async function settle(): Promise<void> {
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
  }

  /** `reply`: the brief of the server. `null`: the call fails. */
  async function show(conversations = [conversation], reply: Brief | null = brief): Promise<void> {
    fixture = TestBed.createComponent(AskComponent);
    page = fixture.nativeElement;
    await settle();
    http.expectOne('/api/starters?screen=ask').flush({ items: [starter] });
    http.expectOne('/api/conversations').flush({ items: conversations });
    http
      .expectOne('/api/brief')
      .flush(reply, reply ? {} : { status: 500, statusText: 'Internal Server Error' });
    await settle();
  }

  async function ask(question = QUESTION): Promise<void> {
    const area = parts('question')[0] as HTMLTextAreaElement;
    area.value = question;
    area.dispatchEvent(new Event('input'));
    parts('ask')[0].click();
    await settle();
  }

  /** Replies to `createTurn` and gives the body that was sent. */
  async function accept(turnId = TURN_ID, conversationId = CONVERSATION_ID): Promise<unknown> {
    const call = http.expectOne('/api/turns');
    call.flush(
      { turn_id: turnId, conversation_id: conversationId },
      { status: 202, statusText: 'Accepted' },
    );
    await settle();
    return call.request.body;
  }

  /** Sends the events of the ended turn. */
  async function end(ended: Turn = turn()): Promise<void> {
    eventsOf(ended).forEach((event) => stream.next(event));
    stream.complete();
    http.expectOne('/api/conversations').flush({ items: [conversation] });
    await settle();
  }

  it('A running turn: shows the latest step, and the ask box is busy', async () => {
    await show();
    await ask();
    expect(await accept()).toEqual({
      origin: 'ask',
      conversation_id: null,
      question: QUESTION,
      suggestion_id: undefined,
      scope: null,
    });
    stream.next({ event: 'status', data: { step: 'routing' } });
    stream.next({ event: 'status', data: { step: 'searching' } });
    await settle();
    expect(text('asked')).toBe(QUESTION);
    expect(text('status')).toBe('Searching the reports…');
    expect(parts('ask')[0].getAttribute('aria-disabled')).toBe('true');
    await ask('A second question');
    http.expectNone('/api/turns');
  });

  it('Blocks arrive: each is shown when its event arrives', async () => {
    await show();
    await ask();
    await accept();
    expect(parts('block')).toEqual([]);
    stream.next({ event: 'source', data: source() });
    stream.next({ event: 'block', data: block() });
    await settle();
    expect(parts('block').length).toBe(1);
    expect(parts('source').length).toBe(1);
  });

  it('The turn ends: shows the saved time, the checks and the suggestions', async () => {
    await show();
    await ask();
    await accept();
    await end();
    expect(text('saved')).toContain('Saved to the record · 26 Sep 2025, 09:15 UTC');
    expect(parts('checks').length).toBe(1);
    parts('suggestions')[0].querySelector('button')?.click();
    await settle();
    const body = await accept(SECOND_ID);
    expect(body).toEqual(
      jasmine.objectContaining({
        question: suggestion.text,
        suggestion_id: 'sg_01',
        conversation_id: CONVERSATION_ID,
      }),
    );
    expect(parts('asked').map((item) => item.textContent?.trim())).toEqual([
      suggestion.text,
      QUESTION,
    ]);
  });

  it('A citation is chosen: shows its source and opens the report at the page', async () => {
    await show();
    await ask();
    await accept();
    await end();
    parts('citation')[0].click();
    await settle();
    const chosen = page.querySelector('[data-testid="source"][aria-current="true"]');
    expect(chosen?.textContent).toContain(source().quote ?? '');
    parts('open-report')[0].click();
    expect(went).toHaveBeenCalledWith(['/reports', 'RPT000123'], {
      queryParams: { page: 3 },
      state: { highlight: source().quote, back: '/' },
    });
  });

  it('A clarification: sends the same question with the company, in the conversation', async () => {
    await show();
    await ask();
    await accept();
    await end(turn({ status: 'declined', blocks: [], sources: [], decline: clarify }));
    parts('option')[1].click();
    expect(await accept(SECOND_ID)).toEqual({
      origin: 'ask',
      conversation_id: CONVERSATION_ID,
      question: QUESTION,
      scope: null,
      company_key: 'ZZRL:XZZB',
    });
  });

  it('The stream fails: shows the text, and the ask box is free again', async () => {
    await show();
    await ask();
    await accept();
    stream.error(new Error('closed'));
    http.expectOne('/api/conversations').flush({ items: [] });
    await settle();
    expect(text('failed')).toBe('The connection was lost before an answer came.');
    await ask('A second question');
    await accept(SECOND_ID);
  });

  it('Too many questions: shows the wait and keeps the question', async () => {
    await show();
    for (const [seconds, wait] of [
      ['45', 'in 45 seconds'],
      ['600', 'in 10 minutes'],
      ['10800', 'in 3 hours'],
    ]) {
      await ask();
      http.expectOne('/api/turns').flush(null, {
        status: 429,
        statusText: 'Too Many Requests',
        headers: { 'Retry-After': seconds },
      });
      await settle();
      expect(text('message')).toBe(`Too many questions. Try again ${wait}.`);
      expect((parts('question')[0] as HTMLTextAreaElement).value).toBe(QUESTION);
      // No question goes out before the time has passed, and the button shows it.
      expect(parts('ask')[0].getAttribute('aria-disabled')).toBe('true');
      parts('ask')[0].click();
      http.expectNone('/api/turns');
      fixture.componentInstance.talk.held = false; // the time has passed
      fixture.detectChanges();
    }
  });

  it('Many earlier conversations: 10 a page, the newest first', async () => {
    const many = Array.from({ length: 12 }, (_, index) => ({
      ...conversation,
      conversation_id: `00000000-0000-4000-8000-0000000000${10 + index}`,
      title: `Question ${index + 1}`,
    }));
    await show(many);
    const titles = () =>
      [...parts('conversations')[0].querySelectorAll('li > button')].map((item) =>
        item.firstChild?.textContent?.trim(),
      );
    expect(titles().length).toBe(10);
    expect(titles()[0]).toBe('Question 1');
    expect(text('page')).toBe('Page 1 of 2');
    parts('next-page')[0].click();
    await settle();
    expect(titles()).toEqual(['Question 11', 'Question 12']);
  });

  it('A conversation is deleted from the list: asked first, and the open one closes', async () => {
    const other = { ...conversation, conversation_id: 'other', title: 'Another question' };
    await show([conversation, other]);
    parts('conversations')[0].querySelector('button')?.click();
    await settle();
    http.expectOne(`/api/conversations/${CONVERSATION_ID}`).flush({ turns: [turn()] });
    await settle();
    expect(parts('asked').length).toBe(1);

    parts('delete')[0].click();
    await settle();
    expect(text('conversations')).toContain('The firm keeps its record.');
    parts('delete-yes')[0].click();
    await settle();
    const call = http.expectOne(`/api/conversations/${CONVERSATION_ID}`);
    expect(call.request.method).toBe('DELETE');
    call.flush(null, { status: 204, statusText: 'No Content' });
    await settle();
    expect(text('conversations')).toBe('Another question 26 Sep 2025');
    expect(parts('asked').length).toBe(0);
    expect(text('empty')).toBeDefined();
  });

  it('The user keeps the conversation: Cancel and Escape send nothing', async () => {
    document.body.append((await show(), page));
    for (const leave of [
      () => parts('delete-no')[0].click(),
      () => parts('delete-no')[0].dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })),
    ]) {
      parts('delete')[0].click();
      await settle();
      leave();
      await settle();
      await new Promise((resolve) => setTimeout(resolve));
      expect(parts('delete-yes').length).toBe(0);
      expect(document.activeElement).toBe(parts('delete')[0]);
    }
    http.expectNone(`/api/conversations/${CONVERSATION_ID}`);
  });

  it('The deletion fails: the line stays, and a reply 404 is no failure', async () => {
    await show();
    parts('delete')[0].click();
    await settle();
    const reply = async (status: number) => {
      parts('delete-yes')[0].click();
      await settle();
      http.expectOne(`/api/conversations/${CONVERSATION_ID}`).flush(null, { status, statusText: 'No' });
      await settle();
    };
    await reply(500);
    expect(text('conversations')).toContain('It was not deleted. Try again.');
    await reply(404);
    expect(text('no-conversations')).toBe('No earlier conversations.');
  });

  it('An earlier conversation is opened: its turns show and no model runs', async () => {
    await show();
    expect(text('conversations')).toBe(`${QUESTION} 26 Sep 2025`);
    parts('conversations')[0].querySelector('button')?.click();
    await settle();
    expect(text('conversation-loading')).toBe('Loading the conversation…');
    expect(parts('empty')).toEqual([]);
    const later = turn({ turn_id: SECOND_ID, question: 'And the risks?' });
    http
      .expectOne(`/api/conversations/${CONVERSATION_ID}`)
      .flush({ conversation_id: CONVERSATION_ID, turns: [turn(), later] });
    await settle();
    expect(parts('conversation-loading')).toEqual([]);
    expect(parts('asked').map((item) => item.textContent?.trim())).toEqual([
      'And the risks?',
      QUESTION,
    ]);
    expect(parts('source').length).toBe(1);
    http.expectNone('/api/turns');
    await ask('What next?');
    expect(await accept(SECOND_ID)).toEqual(
      jasmine.objectContaining({ conversation_id: CONVERSATION_ID }),
    );
  });

  it('Back from a report: the conversation of the address opens and goes on', async () => {
    query.next(convertToParamMap({ conversation: CONVERSATION_ID }));
    await show();
    http
      .expectOne(`/api/conversations/${CONVERSATION_ID}`)
      .flush({ conversation_id: CONVERSATION_ID, turns: [turn()] });
    await settle();
    expect(text('asked')).toBe(QUESTION);
    expect(parts('source').length).toBe(1);
    await ask('What next?');
    expect(await accept(SECOND_ID)).toEqual(
      jasmine.objectContaining({ conversation_id: CONVERSATION_ID }),
    );
    expect(went.calls.mostRecent().args[1].queryParams).toEqual({ conversation: CONVERSATION_ID });

    query.next(convertToParamMap({})); // the link "Ask" of the navigation
    await settle();
    expect(parts('turn')).toEqual([]);
  });

  it('Back from a report: a conversation that is not there gives an empty screen', async () => {
    query.next(convertToParamMap({ conversation: CONVERSATION_ID }));
    await show();
    http
      .expectOne(`/api/conversations/${CONVERSATION_ID}`)
      .flush(null, { status: 404, statusText: 'Not Found' });
    await settle();
    expect(text('message')).toBe('This conversation is not available.');
    await ask();
    expect(await accept()).toEqual(jasmine.objectContaining({ conversation_id: null }));
  });

  it('A new conversation: starts with no identifier and keeps the one of the reply', async () => {
    await show();
    parts('conversations')[0].querySelector('button')?.click();
    http
      .expectOne(`/api/conversations/${CONVERSATION_ID}`)
      .flush({ conversation_id: CONVERSATION_ID, turns: [turn()] });
    await settle();
    parts('new-conversation')[0].click();
    await settle();
    expect(parts('turn')).toEqual([]);
    await ask();
    expect(await accept(TURN_ID, SECOND_ID)).toEqual(
      jasmine.objectContaining({ conversation_id: null }),
    );
    await end(turn({ conversation_id: SECOND_ID }));
    await ask('What next?');
    expect(await accept(SECOND_ID, SECOND_ID)).toEqual(
      jasmine.objectContaining({ conversation_id: SECOND_ID }),
    );
  });

  it('No earlier conversation: the panel says so', async () => {
    await show([]);
    expect(text('no-conversations')).toBe('No earlier conversations.');
  });

  it('Thumbs-down and Copy: are sent to the server', async () => {
    await show();
    await ask();
    await accept();
    await end();
    parts('thumbs-up')[0].click();
    const call = http.expectOne(`/api/turns/${TURN_ID}/feedback`);
    expect(call.request.body).toEqual({ rating: 'up' });
    call.flush(null, { status: 500, statusText: 'Error' });
    await settle();
    // In the foot of its turn, and not far from it.
    expect(text('turn-problem')).toBe('The feedback was not saved. Try again.');
    expect(text('message')).toBe('');
    fixture.componentInstance.talk.recordCopy(turn());
    http.expectOne(`/api/turns/${TURN_ID}/copy`).flush(null);
  });

  it('From a report to all reports: asks the same question with no scope', async () => {
    const scope = { document_id: 'RPT000123' };
    await show();
    expect(text('scope')).toBe('Scope All reports · 208');
    parts('conversations')[0].querySelector('button')?.click();
    http
      .expectOne(`/api/conversations/${CONVERSATION_ID}`)
      .flush({ conversation_id: CONVERSATION_ID, turns: [turn({ scope })] });
    await settle();
    const pressed = () => page.querySelector('[aria-pressed="true"]')?.textContent;
    expect(pressed()).toContain('RPT000123');
    await ask();
    expect(await accept(SECOND_ID)).toEqual(jasmine.objectContaining({ scope }));
    await end(
      turn({ turn_id: SECOND_ID, scope, status: 'declined', blocks: [], decline: askAllReports }),
    );
    parts('ask-all-reports')[0].click();
    const call = http.expectOne('/api/turns');
    expect(call.request.body).toEqual({
      origin: 'ask',
      conversation_id: CONVERSATION_ID,
      question: QUESTION,
    });
    await settle();
    expect(pressed()).toContain('All reports');
  });

  it('From a report to all reports: asks the question of the report screen once', async () => {
    history.replaceState({ navigationId: 7, question: QUESTION }, '');
    await show();
    expect(await accept()).toEqual({ origin: 'ask', conversation_id: null, question: QUESTION });
    expect(history.state).toEqual({ navigationId: 7 });
  });

  it('A call fails: shows the fixed text, and "Try again" reads again', async () => {
    fixture = TestBed.createComponent(AskComponent);
    page = fixture.nativeElement;
    await settle();
    const failed = { error: { code: 'service_problem', message: 'A server text' } };
    http
      .expectOne('/api/starters?screen=ask')
      .flush(failed, { status: 500, statusText: 'Internal Server Error' });
    http
      .expectOne('/api/conversations')
      .flush(failed, { status: 500, statusText: 'Internal Server Error' });
    http.expectOne('/api/brief').flush(brief);
    await settle();
    expect(text('load-failed')).toBe(
      'The starter questions and your conversations could not be loaded.Try again',
    );
    expect(page.textContent).not.toContain('A server text');
    parts('load-failed')[0].querySelector('button')?.click();
    http.match('/api/starters?screen=ask').at(-1)?.flush({ items: [] });
    http
      .match('/api/conversations')
      .filter((call) => !call.cancelled)
      .forEach((call) => call.flush({ items: [] }));
    http
      .match('/api/brief')
      .filter((call) => !call.cancelled)
      .forEach((call) => call.flush(brief));
    await settle();
    expect(parts('load-failed')).toEqual([]);
    expect(text('no-conversations')).toBe('No earlier conversations.');
  });

  it('The brief on the empty ask screen: is read when the screen opens, and shows under the starters', async () => {
    await show();
    expect(text('brief')).toContain('Latest on my names');
    expect(parts('brief-item').map((item) => item.querySelector('p')?.textContent)).toEqual(
      brief.items.map((item) => item.text.replace(/(\d+) (\w{3}) (\d{4})/, '$1\u00a0$2\u00a0$3')),
    );
    expect(parts('starters')[0].compareDocumentPosition(parts('brief')[0])).toBe(
      Node.DOCUMENT_POSITION_FOLLOWING,
    );
  });

  it('A question of the brief: is asked as a starter question is', async () => {
    await show();
    const chip = parts('brief-question')[0];
    chip.focus();
    chip.click();
    await settle();
    // The chip leaves the screen: the focus does not fall on the page body.
    expect(document.activeElement).toBe(parts('question')[0]);
    expect(await accept()).toEqual({
      origin: 'ask',
      conversation_id: null,
      question: brief.items[0].question,
      suggestion_id: undefined,
      scope: null,
    });
    expect(text('asked')).toBe(brief.items[0].question ?? '');
    stream.complete();
    http.expectOne('/api/conversations').flush({ items: [conversation] });
  });

  it('The brief gives way to an answer: no panel while the screen shows a turn', async () => {
    await show();
    expect(parts('brief').length).toBe(1);
    await ask();
    await accept();
    expect(parts('turn').length).toBe(1);
    expect(parts('brief')).toEqual([]);
    await end();
    expect(parts('brief')).toEqual([]);
    parts('new-conversation')[0].click();
    await settle();
    expect(parts('brief').length).toBe(1);
    http.expectNone('/api/brief'); // the brief was read once, when the screen opened
  });

  it('The brief cannot be loaded: the panel says so, and the rest of the screen works', async () => {
    await show([conversation], null);
    expect(text('brief-failed')).toBe('The brief could not be loaded.');
    expect(parts('brief-item')).toEqual([]);
    expect(parts('load-failed')).toEqual([]);
    expect(parts('starters')[0].textContent).toContain(starter.text);
    expect(parts('conversations').length).toBe(1);
    await ask();
    await accept();
    expect(text('asked')).toBe(QUESTION);
    stream.complete();
    http.expectOne('/api/conversations').flush({ items: [conversation] });
  });
});
