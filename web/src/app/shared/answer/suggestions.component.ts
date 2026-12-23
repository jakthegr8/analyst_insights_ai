import { Component, EventEmitter, Input, Output } from '@angular/core';

import { Suggestion } from '../../core/api.types';

/** Up to 3 follow-up chips. */
@Component({
  selector: 'aia-suggestions',
  standalone: false,
  template: `
    @if (items.length) {
      <section data-testid="suggestions">
        <h3>Suggested follow-ups</h3>
        <ul class="chips">
          @for (item of items; track item.suggestion_id) {
            <li>
              <button type="button" (click)="pick.emit(item)">{{ item.text }}</button>
            </li>
          }
        </ul>
      </section>
    }
  `,
  styleUrl: './panel.css',
})
export class SuggestionsComponent {
  @Input() items: Suggestion[] = [];
  @Output() readonly pick = new EventEmitter<Suggestion>();
}
