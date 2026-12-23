import { Component, Input } from '@angular/core';

import { Checks } from '../../core/api.types';

/** The five lines of "Checks on this turn". Stub with the final input; S7 builds it. */
@Component({
  selector: 'aia-checks',
  standalone: false,
  template: '',
})
export class ChecksComponent {
  @Input() checks: Checks | null = null;
}
