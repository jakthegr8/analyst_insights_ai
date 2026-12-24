import { Injectable } from '@angular/core';

import { keep, kept } from './kept';

/**
 * Whether the user wants follow-up suggestions (docs/specs/09-web-ui.md, "The user can turn the
 * suggestions off"). The browser keeps the choice. The start value is on.
 */
@Injectable({ providedIn: 'root' })
export class SuggestionsService {
  on = kept('suggestions') !== 'off';

  set(on: boolean): void {
    this.on = on;
    keep('suggestions', on ? 'on' : 'off');
  }
}
