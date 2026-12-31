import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { Component, OnInit, ViewChild } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, convertToParamMap, Router } from '@angular/router';
import { BehaviorSubject, Subject } from 'rxjs';

import { StreamEvent, Turn } from '../../core/api.types';
import { ConversationListService } from '../../core/conversation-list.service';
import { SessionService } from '../../core/session.service';
import { TurnRunnerService } from '../../core/turn-runner.service';
import { TurnStreamService } from '../../core/turn-stream.service';
import { AnswerModule } from './answer.module';
import { AskBoxComponent } from './ask-box.component';
import { Conversation } from './conversation';
import {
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
  turn,
  TURN_ID,
} from './samples';

/** A screen with a question box and nothing else: the class needs no more. */
@Component({ standalone: false, template: '<aia-ask-box></aia-ask-box>' })
class ScreenComponent implements OnInit {
  readonly talk = new Conversation();
  @ViewChild(AskBoxComponent, { static: true }) box!: AskBoxComponent;

  ngOnInit(): void {
    this.talk.start(this.box);
  }
}

const SECOND_ID = '1c7a2d2f-3b1b-4d68-8e69-2a7a4a1d3b22';

describe('Conversation', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<ScreenComponent>;
  let talk: Conversation;
  let stream: Subject<StreamEvent>;
  let query: BehaviorSubject<ReturnType<typeof convertToParamMap>>;
  let went: jasmine.Spy;

  beforeEach(() => {
    // The user turned the follow-ups on: a question then holds no `suggestions` field.
    localStorage.setItem('aia.suggestions', 'on');
    query = new BehaviorSubject(convertToParamMap({}));
    stream = undefined as never;
    TestBed.configureTestingModule({
      declarations: [ScreenComponent],
      imports: [FormsModule, AnswerModule],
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
    http.verify();
    // A source that a test opened leaves its place in the history: the next test starts clean.
    history.replaceState(null, '');
  });

  function show(): void {
    fixture = TestBed.createComponent(ScreenComponent);
    talk = fixture.componentInstance.talk;
    fixture.detectChanges();
  }

  function load(): void {
    http.expectOne('/api/starters?screen=ask').flush({ items: [starter] });
    http.expectOne('/api/conversations').flush({ items: [conversation] });
    http.expectOne('/api/brief').flush(brief);
  }

  function accept(turnId = TURN_ID): unknown {
    const call = http.expectOne('/api/turns');
    call.flush(
      { turn_id: turnId, conversation_id: CONVERSATION_ID },
      { status: 202, statusText: 'Accepted' },
    );
    return call.request.body;
  }

  it('loads the starters and the list, and the list is the one of the side bar', () => {
    show();
    expect(talk.conversations).toBeNull();
    load();
    expect(talk.starters).toEqual([starter]);
    expect(talk.conversations).toEqual([conversation]);
    expect(talk.brief).toEqual(brief);
    expect(TestBed.inject(ConversationListService).items).toEqual([conversation]);
  });

  it('sends a question with the origin ask, and keeps the conversation in the address', () => {
    show();
    load();
    talk.ask({ text: QUESTION });
    expect(accept()).toEqual({
      origin: 'ask',
      conversation_id: null,
      question: QUESTION,
      suggestion_id: undefined,
      scope: null,
    });
    expect(talk.busy).toBeTrue();
    expect(talk.conversationId).toBe(CONVERSATION_ID);
    expect(went.calls.mostRecent().args[1].queryParams).toEqual({ conversation: CONVERSATION_ID });
    eventsOf(turn()).forEach((event) => stream.next(event));
    stream.complete();
    http.expectOne('/api/conversations').flush({ items: [conversation] });
    expect(talk.busy).toBeFalse();
    expect(talk.turns.map((shown) => shown.status)).toEqual(['answered']);
    expect(talk.selected?.turn_id).toBe(TURN_ID);
  });

  /** The end of the running turn. */
  function end(ended: Turn): void {
    eventsOf(ended).forEach((event) => stream.next(event));
    stream.complete();
    http.expectOne('/api/conversations').flush({ items: [conversation] });
  }

  it('asks the notes only when the switch says so, and starts at the reports again', () => {
    show();
    load();
    expect(talk.answerFrom).toBe('reports');
    talk.answerFrom = 'notes';
    talk.ask({ text: QUESTION });
    expect(accept()).toEqual(jasmine.objectContaining({ sources: 'notes' }));
    end(turn({ evidence_from: 'notes' }));
    expect(talk.answerFrom).withContext('the same conversation').toBe('notes');
    talk.askReports(talk.turns[0]);
    expect(accept(SECOND_ID)).toEqual(
      jasmine.objectContaining({ question: QUESTION, sources: 'reports' }),
    );
    expect(talk.answerFrom).toBe('reports');
    end(turn({ turn_id: SECOND_ID }));
    talk.answerFrom = 'both';
    talk['clear']();
    expect(talk.answerFrom).toBe('reports');
  });

  it('asks the question of the list of notes of the notes only', () => {
    history.replaceState({ question: 'What is the net debt?', answerFrom: 'notes' }, '');
    show();
    load();
    expect(accept()).toEqual(
      jasmine.objectContaining({ question: 'What is the net debt?', sources: 'notes' }),
    );
    expect(history.state.question).toBeUndefined();
  });

  it('asks a failed question of the same sources again, and a note can set the switch', () => {
    history.replaceState({ answerFrom: 'notes' }, '');
    show();
    load();
    expect(talk.answerFrom).toBe('notes');
    expect(history.state.answerFrom).toBeUndefined();
    talk.answerFrom = 'reports';
    talk.askAgain({ ...turn({ evidence_from: 'both' }), status: 'failed' } as never);
    expect(accept()).toEqual(jasmine.objectContaining({ sources: 'both' }));
    end(turn({ evidence_from: 'both' }));
  });

  it('leads from a source to the place in the note', () => {
    show();
    load();
    talk.openReport(source({ kind: 'note', note_id: 'n1', document_id: null, place: 'Page 14' }));
    expect(went.calls.mostRecent().args[0]).toEqual(['/notes', 'n1']);
    expect(went.calls.mostRecent().args[1].queryParams).toEqual({ page: 14 });
  });

  it('counts the running turns of every screen, and says when one ended', () => {
    const runner = TestBed.inject(TurnRunnerService);
    let ended = 0;
    runner.ended.subscribe(() => (ended += 1));
    show();
    load();
    talk.ask({ text: QUESTION });
    expect(runner.running).withContext('not accepted yet').toBe(0);
    accept();
    expect(runner.running).toBe(1);
    stream.complete();
    http.expectOne('/api/conversations').flush({ items: [] });
    expect(runner.running).toBe(0);
    expect(ended).toBe(1);
  });

  it('opens the conversation of the address, newest turn first, with its report as the scope', () => {
    query.next(convertToParamMap({ conversation: CONVERSATION_ID }));
    show();
    load();
    const first = turn({ scope: { document_id: 'RPT000123' } });
    const second = turn({ turn_id: SECOND_ID, scope: { document_id: 'RPT000123' } });
    http.expectOne(`/api/conversations/${CONVERSATION_ID}`).flush({ turns: [first, second] });
    expect(talk.turns.map((shown) => shown.turn_id)).toEqual([SECOND_ID, TURN_ID]);
    expect(talk.selectedId).toBe(SECOND_ID);
    expect([talk.reportId, talk.oneReport]).toEqual(['RPT000123', true]);
    http.expectNone('/api/turns');
  });

  it('shows the sources of the turn that the user chose, and marks the source of a citation', () => {
    query.next(convertToParamMap({ conversation: CONVERSATION_ID }));
    show();
    load();
    const first = turn();
    const second = turn({ turn_id: SECOND_ID, sources: [] });
    http.expectOne(`/api/conversations/${CONVERSATION_ID}`).flush({ turns: [first, second] });
    talk.select(first, source());
    expect([talk.selected?.turn_id, talk.activeSource]).toEqual([TURN_ID, 1]);
    talk.select(second);
    expect([talk.selected?.turn_id, talk.activeSource]).toEqual([SECOND_ID, null]);
  });

  it('leaves the conversation when the address has none any more', () => {
    query.next(convertToParamMap({ conversation: CONVERSATION_ID }));
    show();
    load();
    http.expectOne(`/api/conversations/${CONVERSATION_ID}`).flush({ turns: [turn()] });
    query.next(convertToParamMap({}));
    expect(talk.turns).toEqual([]);
    expect(talk.conversationId).toBeNull();
    talk.ask({ text: QUESTION });
    expect(accept()).toEqual(jasmine.objectContaining({ conversation_id: null }));
    stream.complete();
    http.expectOne('/api/conversations').flush({ items: [] });
  });

  it('gives the question back to the box when the server takes no more questions', () => {
    show();
    load();
    talk.ask({ text: QUESTION });
    http
      .expectOne('/api/turns')
      .flush(null, { status: 429, statusText: 'Too Many', headers: { 'Retry-After': '45' } });
    expect(talk.message).toBe('Too many questions. Try again in 45 seconds.');
    expect(fixture.componentInstance.box.text).toBe(QUESTION);
    expect(talk.busy).toBeFalse();
  });

  it('Too many questions: no question goes out before the time of the server has passed', () => {
    jasmine.clock().install();
    try {
      show();
      load();
      talk.ask({ text: QUESTION });
      http
        .expectOne('/api/turns')
        .flush(null, { status: 429, statusText: 'Too Many', headers: { 'Retry-After': '45' } });
      expect(talk.held).toBeTrue();
      talk.ask({ text: QUESTION });
      http.expectNone('/api/turns');
      jasmine.clock().tick(44_000);
      expect(talk.held).toBeTrue();
      jasmine.clock().tick(1_000);
      expect(talk.held).toBeFalse();
      talk.ask({ text: QUESTION });
      accept();
      stream.complete();
      http.expectOne('/api/conversations').flush({ items: [] });
    } finally {
      jasmine.clock().uninstall();
    }
  });

  it('says that the connection is lost when a question cannot be sent', () => {
    show();
    load();
    talk.ask({ text: QUESTION });
    http.expectOne('/api/turns').error(new ProgressEvent('error'));
    expect(talk.message).toBe('No connection to the server. Check the network, then ask again.');
    expect(fixture.componentInstance.box.text).toBe(QUESTION);
    expect(talk.held).toBeFalse();
  });

  it('A running turn is stopped: what came stays, and the stream is read no more', () => {
    show();
    load();
    talk.ask({ text: QUESTION });
    accept();
    stream.next({ event: 'block', data: block() });
    talk.stopRun();
    http.expectOne('/api/conversations').flush({ items: [conversation] });
    expect(talk.busy).toBeFalse();
    expect(stream.observed).toBeFalse();
    expect(talk.turns.map((shown) => [shown.stopped, shown.blocks.length])).toEqual([[true, 1]]);
    // A stop before the server took the question gives the question back to the box.
    talk.ask({ text: 'A second question' });
    talk.stopRun();
    expect(http.expectOne('/api/turns').cancelled).toBeTrue();
    http.expectOne('/api/conversations').flush({ items: [conversation] });
    expect(fixture.componentInstance.box.text).toBe('A second question');
  });

  it('asks the question of a failed turn again, with its scope', () => {
    show();
    load();
    const scope = { document_id: 'RPT000123' };
    talk.askAgain(turn({ status: 'failed', scope }));
    expect(accept()).toEqual(jasmine.objectContaining({ question: QUESTION, scope }));
    stream.complete();
    http.expectOne('/api/conversations').flush({ items: [] });
  });

  it('moves the focus to the question box when a starter or a follow-up is chosen', () => {
    show();
    load();
    talk.ask({ text: starter.text, suggestion_id: starter.suggestion_id });
    expect(document.activeElement).toBe(fixture.componentInstance.box.box.nativeElement);
    accept();
    stream.complete();
    http.expectOne('/api/conversations').flush({ items: [] });
  });

  it('says in its turn that a feedback or a copy was not saved', () => {
    show();
    load();
    talk.turns = [turn()];
    talk.sendFeedback(turn(), { rating: 'up' });
    http.expectOne(`/api/turns/${TURN_ID}/feedback`).flush(null, { status: 500, statusText: 'Error' });
    expect(talk.turns).toEqual([{ ...turn(), feedback: 'failed' }]);
    for (const [rating, held] of [['up', 'up'], ['none', null]] as const) {
      talk.sendFeedback(turn(), { rating });
      http.expectOne(`/api/turns/${TURN_ID}/feedback`).flush(null);
      expect(talk.turns).toEqual([{ ...turn(), rating: held, feedback: 'sent' }]);
    }
    expect(talk.message).toBe('');
    talk.recordCopy(turn());
    expect(talk.problemOf(turn())).toBe('');
    http.expectOne(`/api/turns/${TURN_ID}/copy`).flush(null, { status: 500, statusText: 'Error' });
    expect(talk.problemOf(turn())).toBe(
      'The answer is on the clipboard, but the copy was not saved to the record. Copy it again.',
    );
  });

  it('names the company that the user chose, and the choice in the clarification', () => {
    const unclear = turn({ status: 'declined', blocks: [], sources: [], decline: clarify });
    query.next(convertToParamMap({ conversation: CONVERSATION_ID }));
    show();
    load();
    const chosen = turn({ turn_id: SECOND_ID, company_key: 'ZZRL:XZZB' });
    http
      .expectOne(`/api/conversations/${CONVERSATION_ID}`)
      .flush({ turns: [unclear, chosen], ratings: { [SECOND_ID]: 'down' } });
    const [second, first] = talk.turns;
    expect([talk.companyOf(first), talk.companyOf(second)]).toEqual([
      '',
      'Sample Rail Holdings Co. (ZZRL, XZZB)',
    ]);
    expect([talk.chosenOf(first), talk.chosenOf(second)]).toEqual(['ZZRL:XZZB', null]);
    expect([first.rating, second.rating]).toEqual([undefined, 'down']);
    // "Ask again" keeps the company.
    talk.askAgain(second);
    expect(accept('3')).toEqual(jasmine.objectContaining({ company_key: 'ZZRL:XZZB' }));
    // The user stops it: the focus goes to the box, and the question can be changed there.
    talk.stopRun();
    http.expectOne('/api/conversations').flush({ items: [] });
    const { box } = fixture.componentInstance;
    expect(document.activeElement).toBe(box.box.nativeElement);
    talk.edit(talk.turns[0]);
    expect(box.text).toBe(QUESTION);
  });

  it('One list fails: the other parts show, and the text names the list', () => {
    show();
    http.expectOne('/api/starters?screen=ask').flush({ items: [starter] });
    http.expectOne('/api/conversations').flush(null, { status: 500, statusText: 'Error' });
    http.expectOne('/api/brief').flush(brief);
    expect([talk.starters, talk.brief]).toEqual([[starter], brief]);
    expect(talk.retryText).toBe('Your conversations could not be loaded.');
    talk.retry!();
    load();
    expect(talk.retry).toBeNull();
  });

  it('Back from a report: the turn and the source that the user left show as chosen', () => {
    query.next(convertToParamMap({ conversation: CONVERSATION_ID }));
    show();
    load();
    const later = turn({ turn_id: SECOND_ID });
    http.expectOne(`/api/conversations/${CONVERSATION_ID}`).flush({ turns: [turn(), later] });
    talk.select(turn(), source());
    talk.openReport(source());
    expect(history.state.place).toEqual({ turn: TURN_ID, source: 1 });
    expect(went.calls.mostRecent().args[0]).toEqual(['/reports', 'RPT000123']);
    // Back: the screen opens again, and the address of that entry still holds the place.
    fixture.destroy();
    show();
    load();
    http.expectOne(`/api/conversations/${CONVERSATION_ID}`).flush({ turns: [turn(), later] });
    expect([talk.selectedId, talk.activeSource]).toEqual([TURN_ID, 1]);
    history.replaceState(null, '');
  });

  describe('The way back while an answer runs', () => {
    const running = (id = TURN_ID) =>
      turn({ turn_id: id, status: 'running', suggestions: [], record_saved_at: null });

    function reopen(turns: unknown[]): void {
      query.next(convertToParamMap({ conversation: CONVERSATION_ID }));
      show();
      load();
      http.expectOne(`/api/conversations/${CONVERSATION_ID}`).flush({ turns });
    }

    for (const earlier of [[], [turn({ turn_id: SECOND_ID })]]) {
      it(`goes on to its end, after ${earlier.length} earlier turns`, () => {
        reopen([...earlier, running()]);
        expect(talk.busy).toBeTrue();
        expect(talk.message).toBe('');
        expect(talk.selectedId).toBe(TURN_ID);
        eventsOf(turn()).forEach((event) => stream.next(event));
        stream.complete();
        http.expectOne('/api/conversations').flush({ items: [conversation] });
        expect(talk.busy).toBeFalse();
        expect(talk.turns).toEqual([turn(), ...earlier]);
      });
    }

    it('keeps the source that the user left for a report', () => {
      history.replaceState({ place: { turn: TURN_ID, source: 1 } }, '');
      reopen([running()]);
      eventsOf(turn())
        .slice(0, 4)
        .forEach((event) => stream.next(event));
      expect([talk.selectedId, talk.activeSource]).toEqual([TURN_ID, 1]);
      expect(talk.selected?.sources).toEqual([source()]);
    });

    it('can be stopped, and stops with its screen', () => {
      reopen([running()]);
      talk.stopRun();
      http.expectOne('/api/conversations').flush({ items: [] });
      expect([talk.busy, stream.observed, talk.turns[0].stopped]).toEqual([false, false, true]);
      talk.open(CONVERSATION_ID);
      http.expectOne(`/api/conversations/${CONVERSATION_ID}`).flush({ turns: [running()] });
      expect(stream.observed).toBeTrue();
      fixture.destroy();
      expect(stream.observed).toBeFalse();
    });

    it('follows a stopped turn that still runs and the turn after it', () => {
      const streams: Subject<StreamEvent>[] = [];
      spyOn(TestBed.inject(TurnStreamService), 'open').and.callFake(() => {
        streams.push(new Subject());
        return streams[streams.length - 1];
      });
      reopen([running(SECOND_ID), running()]);
      expect(streams.length).toBe(2);
      streams[0].next({ event: 'done', data: turn({ turn_id: SECOND_ID }) });
      streams[0].complete();
      expect(talk.busy).toBeTrue();
      streams[1].next({ event: 'done', data: turn() });
      streams[1].complete();
      http.expectOne('/api/conversations').flush({ items: [] });
      expect(talk.busy).toBeFalse();
      expect(talk.turns).toEqual([turn(), turn({ turn_id: SECOND_ID })]);
    });

    it('opens no stream for ended turns, and a conversation of nobody is not available', () => {
      reopen([turn()]);
      expect([talk.busy, stream]).toEqual([false, undefined as never]);
      talk.open(CONVERSATION_ID);
      http
        .expectOne(`/api/conversations/${CONVERSATION_ID}`)
        .flush(null, { status: 404, statusText: 'Not Found' });
      expect(talk.message).toBe('This conversation is not available.');
      expect(talk.turns).toEqual([]);
    });
  });

  it('stops with its screen: a reply that comes later changes nothing', () => {
    query.next(convertToParamMap({ conversation: CONVERSATION_ID }));
    show();
    load();
    const open = http.expectOne(`/api/conversations/${CONVERSATION_ID}`);
    fixture.destroy();
    expect(open.cancelled).toBeTrue();
    expect(talk.turns).toEqual([]);
  });
});
