import { Component, inject } from '@angular/core';

import { View, ViewService } from './view.service';

/** The switch "Classic / Chat". Each view shows it: delete it when one view goes. */
@Component({
  selector: 'aia-view-switch',
  standalone: false,
  template: `
    <div role="group" aria-label="View" data-testid="view-switch">
      <span aria-hidden="true">View</span>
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
    div {
      display: flex;
      align-items: center;
      gap: 6px;
      font-size: 14px;
    }

    span {
      margin-right: 2px;
      font-size: 13px;
      letter-spacing: 1px;
      text-transform: uppercase;
      color: var(--aia-muted);
    }

    button {
      min-height: 32px;
      padding: 0 14px;
      border: 1px solid var(--aia-line-strong);
      border-radius: var(--aia-radius-pill);
      background: var(--aia-paper);
      color: var(--aia-ink);
      font: inherit;
    }

    button[aria-pressed='true'] {
      border-color: var(--aia-ink);
      background: var(--aia-ink);
      color: var(--aia-paper);
      font-weight: 600;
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
