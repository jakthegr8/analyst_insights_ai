import { Component, EventEmitter, Input, Output } from '@angular/core';

import { Suggestion } from '../../core/api.types';

/** Up to 3 follow-up chips. Stub with the final input and output; S7 builds it. */
@Component({
  selector: 'aia-suggestions',
  standalone: false,
  template: '',
})
export class SuggestionsComponent {
  @Input() items: Suggestion[] = [];
  @Output() readonly pick = new EventEmitter<Suggestion>();
}
