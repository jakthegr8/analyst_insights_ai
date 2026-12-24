import { CommonModule } from '@angular/common';
import { Component, EventEmitter, Input, NgModule, Output } from '@angular/core';

/** The pages of a list that the screen holds whole: which page shows, and its rows. */
export class Pages {
  private chosen = 1;

  constructor(readonly size: number) {}

  /** The number of pages of the list. At least 1. */
  count(rows: readonly unknown[] | null | undefined): number {
    return Math.max(1, Math.ceil((rows?.length ?? 0) / this.size));
  }

  /** The page that shows: the last one when the list got shorter. */
  page(rows: readonly unknown[] | null | undefined): number {
    return Math.min(this.chosen, this.count(rows));
  }

  /** The rows of the page that shows. */
  of<T>(rows: readonly T[] | null | undefined): T[] {
    const page = this.page(rows);
    return (rows ?? []).slice((page - 1) * this.size, page * this.size);
  }

  go(page: number): void {
    this.chosen = Math.max(1, page);
  }
}

/**
 * The page buttons under a list: Previous, "Page 2 of 5", Next. A list of one page shows none.
 * The class `small` on the part gives the small form, for a side bar.
 */
@Component({
  selector: 'aia-pager',
  standalone: false,
  template: `
    @if (pages > 1) {
      <nav [attr.aria-label]="label">
        <button
          type="button"
          data-testid="previous-page"
          [attr.aria-disabled]="busy || page <= 1"
          (click)="go(page - 1)"
        >
          Previous
        </button>
        <span data-testid="page" aria-live="polite">Page {{ page }} of {{ pages }}</span>
        <button
          type="button"
          data-testid="next-page"
          [attr.aria-disabled]="busy || page >= pages"
          (click)="go(page + 1)"
        >
          Next
        </button>
      </nav>
    }
  `,
  styleUrl: './pager.component.css',
})
export class PagerComponent {
  @Input() page = 1;
  @Input() pages = 1;
  /** The name of the buttons for a screen reader: "Pages of the report list". */
  @Input() label = 'Pages';
  /** The list loads: the buttons wait. */
  @Input() busy = false;
  @Output() readonly pageChange = new EventEmitter<number>();

  /**
   * A button that is not active is `aria-disabled`, not `disabled`: it keeps the focus when the
   * list loads or ends, so a keyboard user can press it again. Its press does nothing meanwhile.
   */
  go(page: number): void {
    if (!this.busy && page >= 1 && page <= this.pages) this.pageChange.emit(page);
  }
}

@NgModule({ declarations: [PagerComponent], imports: [CommonModule], exports: [PagerComponent] })
export class PagerModule {}
