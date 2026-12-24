import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { Component, OnInit, ViewChild } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, convertToParamMap, Router } from '@angular/router';
import { BehaviorSubject, Subject } from 'rxjs';

import { StreamEvent } from '../../core/api.types';
import { ConversationListService } from '../../core/conversation-list.service';
import { SessionService } from '../../core/session.service';
import { TurnRunnerService } from '../../core/turn-runner.service';
import { TurnStreamService } from '../../core/turn-stream.service';
import { AnswerModule } from './answer.module';
import { AskBoxComponent } from './ask-box.component';
import { Conversation } from './conversation';
import {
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
    query = new BehaviorSubject(convertToParamMap({}));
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

  afterEach(() => http.verify());

  function show(): void {
    fixture = TestBed.createComponent(ScreenComponent);
    talk = fixture.componentInstance.talk;
    fixture.detectChanges();
  }

  function load(): void {
    http.expectOne('/api/starters?screen=ask').flush({ items: [starter] });
    http.expectOne('/api/conversations').flush({ items: [conversation] });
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
