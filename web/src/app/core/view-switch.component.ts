import { Component, inject } from '@angular/core';

import { View, ViewService } from './view.service';

/**
 * The switch "Classic / Chat": a tab that floats at the right edge of the window, at one place in
 * both views. It takes no room of a screen. Delete it when one view goes.
 */
@Component({
  selector: 'aia-view-switch',
  standalone: false,
  template: `
    <div role="group" aria-label="View" data-testid="view-switch">
      @for (item of views; track item.view) {
        <button
          type="button"
          [attr.aria-pressed]="view.view === item.view"
          (click)="view.use(item.view)"
        >
          {{ item.text }}
        </button>
      }
    </div>
  `,
  styles: `
    :host {
      position: fixed;
      top: 50%;
      right: 0;
      /* Over the screen and its side navs, under a menu of the library. */
      z-index: 900;
      transform: translateY(-50%);
      /* On the host: Safari gives a host with horizontal text no width, and the tab then hangs
         outside the window. */
      writing-mode: vertical-rl;
    }

    /* The text runs down the edge: the tab is as narrow as one line. */
    div {
      display: flex;
      box-shadow: var(--aia-float-shadow);
    }

    button {
      padding: 10px 4px;
      border: 1px solid var(--aia-brand);
      border-right: 0;
      background: var(--aia-paper);
      color: var(--aia-brand);
      font: inherit;
      font-size: 12px;
      font-weight: 500;
      line-height: 16px;
      letter-spacing: var(--aia-caps-spacing);
      text-transform: uppercase;
    }

    button:first-of-type {
      border-radius: var(--aia-radius-button) 0 0 0;
    }

    button + button {
      border-top: 0;
      border-radius: 0 0 0 var(--aia-radius-button);
    }

    button[aria-pressed='true'] {
      background: var(--aia-brand);
      color: var(--aia-paper);
    }

    /* A narrow window has little room at its edge: the tab is as thin as a touch target may be
       (24 pixels). */
    @media (max-width: 600px) {
      button {
        padding: 8px 4px;
        font-size: 10px;
        line-height: 15px;
      }
    }

    @media print {
      :host {
        display: none;
      }
    }
  `,
})
export class ViewSwitchComponent {
  readonly view = inject(ViewService);
  readonly views: { view: View; text: string }[] = [
    { view: 'classic', text: 'Classic' },
    { view: 'chat', text: 'Chat' },
  ];
}
