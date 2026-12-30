import { TestBed } from '@angular/core/testing';
import { BehaviorSubject } from 'rxjs';

import { SessionState } from './api.types';
import { DraftService } from './draft.service';
import { SessionService } from './session.service';

describe('DraftService', () => {
  const signedIn = (user_key: string) => ({ user: { user_key } }) as SessionState;

  function make() {
    const state$ = new BehaviorSubject<SessionState | null>(signedIn('u_1'));
    const session = {
      state$,
      ended: false,
      get state() {
        return state$.value;
      },
    };
    TestBed.configureTestingModule({ providers: [{ provide: SessionService, useValue: session }] });
    return { session, draft: TestBed.inject(DraftService) };
  }

  it('keeps the text while the user is on another screen', () => {
    const { draft } = make();
    draft.keep('What is new?');
    expect(draft.read()).toBe('What is new?');
  });

  it('A sign-out drops the text, also when the screen closes after it', () => {
    const { draft, session } = make();
    draft.keep('What is new?');
    session.state$.next(null);
    draft.keep('What is new?');
    session.state$.next(signedIn('u_1'));
    expect(draft.read()).toBe('');
  });

  it('A session that ended by itself: the same user gets the text, and another one does not', () => {
    const { draft, session } = make();
    for (const [next, text] of [
      ['u_1', 'What is new?'],
      ['u_2', ''],
    ]) {
      session.ended = true;
      session.state$.next(null);
      draft.keep('What is new?');
      session.ended = false;
      session.state$.next(signedIn(next));
      expect(draft.read()).withContext(next).toBe(text);
    }
  });
});
