import { Component, EventEmitter, Input, Output } from '@angular/core';

import { Brief } from '../../core/api.types';
import { AskEvent } from './ask-box.component';

/**
 * The panel "Latest on my names" of an ask screen with no turn: the items of `getBrief`, each
 * with its date, its sentence, its question as a chip and a link to its report. The screen
 * loads the brief and asks the question that the user chooses.
 */
@Component({
  selector: 'aia-brief',
  standalone: false,
  templateUrl: './brief.component.html',
  styleUrls: ['./panel.css', './brief.component.css'],
})
export class BriefComponent {
  /** `null`: the brief is not there. */
  @Input() brief: Brief | null = null;
  /** `getBrief` failed. */
  @Input() failed = false;
  /** No question can be sent now. */
  @Input() busy = false;
  @Output() readonly ask = new EventEmitter<AskEvent>();

  /** A brief with no item and no restricted name, of a user with names, shows no panel. */
  get shown(): boolean {
    const brief = this.brief;
    return (
      this.failed ||
      (!!brief && (!brief.has_names || !!brief.items.length || !!brief.restricted.length))
    );
  }

  choose(question: string): void {
    if (!this.busy) this.ask.emit({ text: question });
  }

  /** A date in the text stays on one line: "26 Sep 2025". */
  whole(text: string): string {
    return text.replace(/\b(\d{1,2}) ([A-Z][a-z]{2}) (\d{4})\b/g, '$1\u00a0$2\u00a0$3');
  }

  reportLink(documentId: string): string {
    return `#/reports/${encodeURIComponent(documentId)}`;
  }
}
