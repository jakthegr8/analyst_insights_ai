import { Component, Input } from '@angular/core';

import { ResultsComparison } from '../core/api.types';

/** A difference: an arrow for its direction, a colour for good or bad, and the words. */
@Component({
  selector: 'aia-gap',
  standalone: false,
  template: `
    @if (!value) {
      <span class="none">{{ none }}</span>
    } @else {
      @if (base) {
        {{ value.text }}<br />
      }
      <span class="gap" [class.good]="value.good === true" [class.bad]="value.good === false">
        @if (value.direction === 'level') {
          {{ words ? 'Level' : 'No change' }}
        } @else {
          <span aria-hidden="true">{{ value.direction === 'above' ? '▲' : '▼' }}</span>
          {{ value.difference }}
          <span [class.visually-hidden]="!words">{{
            words ? value.direction : value.direction === 'above' ? 'higher' : 'lower'
          }}</span>
        }
      </span>
    }
  `,
  styles: `
    .gap {
      white-space: nowrap;
      font-weight: 500;
    }
    .good {
      color: var(--aia-good);
    }
    .bad {
      color: var(--aia-brand);
    }
    .none {
      color: var(--aia-muted);
    }
  `,
})
export class GapComponent {
  @Input({ required: true }) value!: ResultsComparison | null;
  /** Shows the value that the figure is compared with too. */
  @Input() base = false;
  /** Says "above" or "below". Without it, a change on the year. */
  @Input() words = true;
  @Input() none = 'Not stated';
}
