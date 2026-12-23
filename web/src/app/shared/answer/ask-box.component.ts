import { Component, EventEmitter, Input, Output } from '@angular/core';

import { Suggestion } from '../../core/api.types';

/** What the user asks: the text, and the starter or follow-up that it came from, if any. */
export interface AskEvent {
  text: string;
  suggestion_id?: string;
}

/**
 * The question box: a text area of up to 2,000 characters with a counter, the company
 * type-ahead and the starter chips. Stub with the final inputs and outputs; S7 builds it.
 */
@Component({
  selector: 'aia-ask-box',
  standalone: false,
  template: '',
})
export class AskBoxComponent {
  @Input() placeholder = '';
  @Input() starters: Suggestion[] = [];
  @Input() busy = false;
  @Output() readonly ask = new EventEmitter<AskEvent>();
}
