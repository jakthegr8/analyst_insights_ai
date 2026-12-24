import { Injectable } from '@angular/core';

import { keep, kept } from './kept';

/**
 * Whether the user wants follow-up suggestions (docs/specs/09-web-ui.md, "The user can turn the
 * suggestions off"). The browser keeps the choice. The start value is off: the follow-ups take a
 * model call, and an answer ends sooner without them.
 */
@Injectable({ providedIn: 'root' })
export class SuggestionsService {
  on = kept('suggestions') === 'on';

  set(on: boolean): void {
    this.on = on;
    keep('suggestions', on ? 'on' : 'off');
  }
}
