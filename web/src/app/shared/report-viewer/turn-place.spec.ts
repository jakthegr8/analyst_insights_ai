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
  });

  it('A clarification: sends the same question with the company, in the same conversation', () => {
    doubles.runner.run.and.returnValue(of(TURN));
    place.start({ origin: 'coverage', question: 'What is our target on Sample Rail?' });
    place.choose('ZZRL:XZZA');
    expect(doubles.runner.run.calls.mostRecent().args[0]).toEqual({
      origin: 'coverage',
      question: 'What is our target on Sample Rail?',
      company_key: 'ZZRL:XZZA',
      conversation_id: TURN.conversation_id,
    });
  });

  it('stores the rating and the copy of the turn that is shown', () => {
    doubles.runner.run.and.returnValue(of(TURN));
    place.start({ origin: 'report', question: 'Q' });
    place.feedback({ rating: 'down', reason: 'wrong_source' });
    place.copied();
    expect(doubles.api.sendFeedback).toHaveBeenCalledOnceWith(TURN.turn_id, {
      rating: 'down',
      reason: 'wrong_source',
    });
    expect(doubles.api.recordCopy).toHaveBeenCalledOnceWith(TURN.turn_id);
  });
});
