import { Component, EventEmitter, Input, Output } from '@angular/core';

import { FeedbackRequest, Source, Turn } from '../../core/api.types';

/**
 * One turn, running or ended: status steps, the label, the source line, blocks with
 * citation numbers, view tags and labels, notices, a decline with its offer, the saved time.
 * Stub with the final inputs and outputs; S7 builds it.
 */
@Component({
  selector: 'aia-turn',
  standalone: false,
  template: '',
})
export class TurnComponent {
  @Input({ required: true }) turn!: Turn;
  /** The user opens the source of a citation. */
  @Output() readonly openSource = new EventEmitter<Source>();
  /** The user takes the offer to ask the same question of all reports. */
  @Output() readonly askAllReports = new EventEmitter<void>();
  /** The user chooses a company of a clarification: its `company_key`. */
  @Output() readonly chooseOption = new EventEmitter<string>();
  @Output() readonly feedback = new EventEmitter<FeedbackRequest>();
  // The specification names this output `copy`: the user copies the answer.
  // eslint-disable-next-line @angular-eslint/no-output-native
  @Output() readonly copy = new EventEmitter<void>();
}
