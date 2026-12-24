import { Component, EventEmitter, inject, Input, Output } from '@angular/core';

import { Suggestion } from '../../core/api.types';
import { SuggestionsService } from '../../core/suggestions.service';

/** Up to 3 follow-up chips, and the switch that turns the suggestions off and on. */
@Component({
  selector: 'aia-suggestions',
  standalone: false,
  templateUrl: './suggestions.component.html',
  styleUrls: ['./panel.css', './suggestions.component.css'],
})
export class SuggestionsComponent {
  @Input() items: Suggestion[] = [];
  /** False while the turn runs. The row of the switch shows under a turn that has ended. */
  @Input() ended = true;
  @Output() readonly pick = new EventEmitter<Suggestion>();

  readonly choice = inject(SuggestionsService);
  /** The user turned the suggestions on here: the row stays, and the focus with it. */
  turnedOn = false;
  /** The note on speed shows: from the moment the user turns the suggestions on to its fade. */
  note = false;

  set(on: boolean): void {
    this.choice.set(on);
    this.turnedOn = on;
    this.note = on;
  }
}
