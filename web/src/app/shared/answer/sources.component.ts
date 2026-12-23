import { Component, EventEmitter, Input, Output } from '@angular/core';

import { Source } from '../../core/api.types';

/**
 * The source list: quote, pages, date, the stated rating and target, the current rating and
 * target when the source has `current`, and the newer-report note.
 * Stub with the final inputs and outputs; S7 builds it.
 */
@Component({
  selector: 'aia-sources',
  standalone: false,
  template: '',
})
export class SourcesComponent {
  @Input() sources: Source[] = [];
  /** The number (`no`) of the source that is shown as active, or `null`. */
  @Input() active: number | null = null;
  @Output() readonly openReport = new EventEmitter<Source>();
}
