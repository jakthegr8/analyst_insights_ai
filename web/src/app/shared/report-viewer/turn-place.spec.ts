import { HttpErrorResponse, HttpHeaders } from '@angular/common/http';
import { TestBed } from '@angular/core/testing';
import { of, Subject, throwError } from 'rxjs';

import { ShownTurn } from '../../core/turn-runner.service';
import { TURN } from './sample-replies';
import { serviceDoubles } from './testing';
import { TurnPlace } from './turn-place';

describe('TurnPlace', () => {
  let doubles: ReturnType<typeof serviceDoubles>;
  let place: TurnPlace;

  beforeEach(() => {
    doubles = serviceDoubles();
    TestBed.configureTestingModule({ providers: doubles.providers });
    place = TestBed.runInInjectionContext(() => new TurnPlace());
  });

  it('is busy until the turn ends, and shows each state of it', () => {
    const states = new Subject<ShownTurn>();
    doubles.runner.run.and.returnValue(states);
    place.start({ origin: 'coverage', question: 'Q' });
    expect(place.busy).toBeTrue();
    states.next({ ...TURN, status: 'running', step: 'searching' });
    expect(place.turn?.step).toBe('searching');
    states.next(TURN);
    states.complete();
    expect(place.busy).toBeFalse();
    expect(place.conversationId).toBe(TURN.conversation_id);
  });

  it('drops the running turn when another one starts', () => {
    const first = new Subject<ShownTurn>();
    doubles.runner.run.and.returnValues(first, of(TURN));
    place.start({ origin: 'report', question: 'One' });
    place.start({ origin: 'report', question: 'Two' });
    first.next({ ...TURN, question: 'One' });
    expect(place.turn).toEqual(TURN);
  });

  it('Too many questions: says how long to wait', () => {
    const headers = new HttpHeaders({ 'Retry-After': '40' });
    const error = new HttpErrorResponse({ status: 429, headers });
    doubles.runner.run.and.returnValue(throwError(() => error));
    place.start({ origin: 'report', question: 'Q' });
    expect(place.refused).toBe('Too many questions. Try again in 40 seconds.');
    expect(place.busy).toBeFalse();
    expect(place.returned).toBe('Q'); // for the question box
    doubles.runner.run.and.returnValue(of(TURN));
    place.start({ origin: 'report', question: 'Q' });
    expect(place.returned).toBe('');
  });

  it('Stop: what came of the answer stays, and the next question can go out', () => {
    const states = new Subject<ShownTurn>();
    doubles.runner.run.and.returnValue(states);
    place.start({ origin: 'coverage', question: 'Q' });
    states.next({ ...TURN, status: 'running' });
    place.stop();
    expect(place.turn?.stopped).toBeTrue();
    expect(place.turn?.blocks).toEqual(TURN.blocks);
    expect(place.busy).toBeFalse();
    expect(states.observed).toBeFalse();
  });

  it('A clarification: sends the same question with the company, in the same conversation', () => {
    const question = 'What is our target on Sample Rail?';
    const turn: ShownTurn = { ...TURN, origin: 'coverage', question, scope: null };
    doubles.runner.run.and.returnValue(of(turn));
    place.start({ origin: 'coverage', question });
    place.askAgain(turn, 'ZZRL:XZZA');
    expect(doubles.runner.run.calls.mostRecent().args[0]).toEqual({
      origin: 'coverage',
      question,
      scope: null,
      company_key: 'ZZRL:XZZA',
      conversation_id: TURN.conversation_id,
    });
  });

  it('shows an earlier turn as the server gives it now, and sends no turn', () => {
    const read: unknown[] = [];
    doubles.api.getTurn.and.returnValue(of(TURN));
    place.show(TURN.turn_id, (turn) => read.push(turn));
    expect(doubles.api.getTurn).toHaveBeenCalledOnceWith(TURN.turn_id);
    expect(read).toEqual([TURN]);
    expect(place.turn).toEqual(TURN);
    expect(place.busy).toBeFalse();
    expect(doubles.runner.run).not.toHaveBeenCalled();
    expect(doubles.runner.follow).not.toHaveBeenCalled();
  });

  it('is busy while an earlier turn is read, and follows one that still runs to its end', () => {
    const reply = new Subject<ShownTurn>();
    const states = new Subject<ShownTurn>();
    const running: ShownTurn = { ...TURN, status: 'running', blocks: [] };
    doubles.api.getTurn.and.returnValue(reply);
    doubles.runner.follow.and.returnValue(states);
    place.show(TURN.turn_id, () => undefined);
    expect(place.busy).toBeTrue();
    expect(place.turn).toBeNull();
    reply.next(running);
    reply.complete();
    expect(doubles.runner.follow).toHaveBeenCalledOnceWith(running);
    expect(place.busy).toBeTrue();
    states.next({ ...running, step: 'searching' });
    expect(place.turn?.step).toBe('searching');
    states.next(TURN);
    states.complete();
    expect(place.turn).toEqual(TURN);
    expect(place.busy).toBeFalse();
  });

  it('is empty when an earlier turn is gone, or cannot be read', () => {
    for (const status of [404, 500, 0]) {
      doubles.runner.run.and.returnValue(of(TURN));
      place.start({ origin: 'search', question: 'Q' });
      doubles.api.getTurn.and.returnValue(throwError(() => new HttpErrorResponse({ status })));
      place.show(TURN.turn_id, () => fail('no turn was read'));
      expect(place.turn).withContext(String(status)).toBeNull();
      expect(place.busy).toBeFalse();
      expect(place.refused).toBe('');
    }
  });

  it('drops the read of an earlier turn when a new turn starts', () => {
    const reply = new Subject<ShownTurn>();
    doubles.api.getTurn.and.returnValue(reply);
    doubles.runner.run.and.returnValue(of({ ...TURN, question: 'New' }));
    place.show(TURN.turn_id, () => fail('the read was dropped'));
    place.start({ origin: 'search', question: 'New' });
    expect(reply.observed).toBeFalse();
    expect(place.turn?.question).toBe('New');
  });

  it('stores the rating and the copy of the turn that is shown', () => {
    doubles.runner.run.and.returnValue(of(TURN));
    doubles.runner.rate.and.returnValue(of({ feedback: 'failed' }));
    place.start({ origin: 'report', question: 'Q' });
    place.feedback({ rating: 'down', reason: 'wrong_source' });
    place.copied();
    expect(place.turn?.feedback).toBe('failed');
    expect(doubles.runner.rate).toHaveBeenCalledOnceWith(TURN.turn_id, {
      rating: 'down',
      reason: 'wrong_source',
    });
    expect(doubles.api.recordCopy).toHaveBeenCalledOnceWith(TURN.turn_id);
  });
});
