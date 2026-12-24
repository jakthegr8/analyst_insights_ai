import { Component } from '@angular/core';

import { CREDIT } from './credit';

/**
 * The credit line: a tab that floats at the right edge of the window, in the top corner, with
 * the look of the view switch below it. It takes no room of a screen. It is no control, so a
 * click goes to what lies under it.
 */
@Component({
  selector: 'aia-credit',
  standalone: false,
  template: '<p data-testid="credit">{{ credit }}</p>',
  styles: `
    :host {
      position: fixed;
      top: 12px;
      right: 0;
      /* Over the screen and its side navs, under a menu of the library. */
      z-index: 900;
      pointer-events: none;
    }

    /* The text runs down the edge: the tab is as narrow as one line. */
    p {
      margin: 0;
      padding: 10px 4px;
      border: 1px solid var(--aia-brand);
      border-right: 0;
      border-radius: var(--aia-radius-button) 0 0 var(--aia-radius-button);
      background: var(--aia-paper);
      box-shadow:
        0 3px 5px -1px rgb(0 0 0 / 20%),
        0 6px 10px rgb(0 0 0 / 14%);
      color: var(--aia-brand);
      font-size: 11px;
      font-weight: 500;
      line-height: 16px;
      letter-spacing: var(--aia-caps-spacing);
      text-transform: uppercase;
      white-space: nowrap;
      writing-mode: vertical-rl;
    }

    /* A window this low has no room for the tab above the view switch. */
    @media (max-height: 640px) {
      :host {
        display: none;
      }
    }

    @media print {
      :host {
        display: none;
      }
    }
  `,
})
export class CreditComponent {
  readonly credit = CREDIT;
}
