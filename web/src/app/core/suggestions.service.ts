import { inject, Injectable } from '@angular/core';
import { filter, map, Observable, of, tap } from 'rxjs';

import { ApiService } from './api.service';
import { Suggestion } from './api.types';
import { keep, kept } from './kept';
import { SessionService } from './session.service';

/**
 * Whether the user wants follow-up suggestions (docs/specs/09-web-ui.md, "The user can turn the
 * suggestions off"). The browser keeps the choice. The start value is off: the follow-ups take a
 * model call, and an answer ends sooner without them.
 */
@Injectable({ providedIn: 'root' })
export class SuggestionsService {
  private readonly api = inject(ApiService);
  /** The suggestions that came after their turn, by turn: a screen that opens again has them. */
  private readonly later = new Map<string, Suggestion[]>();

  on = kept('suggestions') === 'on';

  constructor() {
    // The next user of this browser must not see the questions of this one.
    inject(SessionService)
      .state$.pipe(filter((state) => !state))
      .subscribe(() => this.later.clear());
  }

  set(on: boolean): void {
    this.on = on;
    keep('suggestions', on ? 'on' : 'off');
  }

  /** The suggestions of an answer that was asked without them. */
  find(turnId: string): Observable<Suggestion[]> {
    const found = this.later.get(turnId);
    if (found) return of(found);
    return this.api.suggestLater(turnId).pipe(
      map(({ items }) => items),
      tap((items) => this.later.set(turnId, items)),
    );
  }
}
