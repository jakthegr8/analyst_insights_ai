import { Component, ElementRef, EventEmitter, inject, Input, Output } from '@angular/core';

import { Source } from '../../core/api.types';

/**
 * The source list: quote, pages, date, the stated rating and target, the current rating and
 * target when the source has `current`, and the newer-report note.
 */
@Component({
  selector: 'aia-sources',
  standalone: false,
  templateUrl: './sources.component.html',
  styleUrl: './panel.css',
})
export class SourcesComponent {
  @Input() sources: Source[] = [];
  /** The number (`no`) of the source that is shown as active, or `null`. */
  @Input() active: number | null = null;
  @Output() readonly openReport = new EventEmitter<Source>();

  private readonly host: ElementRef<HTMLElement> = inject(ElementRef);

  /** Moves the focus to the active source, after the user chose its number in an answer. */
  focusActive(): void {
    // After the change of `active` is on the screen.
    setTimeout(() => this.host.nativeElement.querySelector<HTMLElement>('.active')?.focus());
  }

  readonly pagesOf = pages;

  reportLink(documentId: string): string {
    return `#/reports/${encodeURIComponent(documentId)}`;
  }
}

/** "page 3", "pages 3 to 4", or nothing for a source with no page. */
export function pages(source: Source): string {
  const { page_from: from, page_to: to } = source;
  if (from === null) return '';
  return to === null || to === from ? `page ${from}` : `pages ${from} to ${to}`;
}
