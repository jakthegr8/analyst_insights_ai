import { Injectable } from '@angular/core';

import { keep, kept } from './kept';

/** The keys that act alone, Space and R. The user can turn them off (WCAG 2.1.4). */
@Injectable({ providedIn: 'root' })
export class SingleKeysService {
  private chosen = kept('keys') !== 'off';

  get on(): boolean {
    return this.chosen;
  }
  set on(on: boolean) {
    this.chosen = on;
    keep('keys', on ? 'on' : 'off');
  }
}
