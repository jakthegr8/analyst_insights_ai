import { CommonModule } from '@angular/common';
import { Component, ElementRef, inject, Input, NgModule } from '@angular/core';

import { ConversationSummary } from './api.types';
import { ICONS } from './chat-frame/icons';
import { ConversationListService } from './conversation-list.service';

/**
 * The control that deletes a conversation of a list: a bin, then a question with "Delete" and
 * "Cancel" (docs/specs/09-web-ui.md, "The user deletes a conversation"). It stands in the `li`.
 */
@Component({
  selector: 'aia-delete-conversation',
  standalone: false,
  host: { '[class.asks]': 'asks' },
  template: `
    @if (asks) {
      <div
        role="group"
        [attr.aria-label]="'Delete ' + item.title"
        (keydown.escape)="$event.stopPropagation(); cancel()"
      >
        <p>Delete this conversation? You will not see it again. The firm keeps its record.</p>
        <button
          type="button"
          class="yes"
          data-testid="delete-yes"
          [attr.aria-busy]="busy"
          (click)="delete()"
        >
          Delete
        </button>
        <button type="button" data-testid="delete-no" (click)="cancel()">Cancel</button>
        @if (failed) {
          <p role="alert">It was not deleted. Try again.</p>
        }
      </div>
    } @else {
      <button
        type="button"
        class="bin"
        data-testid="delete"
        title="Delete"
        [attr.aria-label]="'Delete ' + item.title"
        (click)="ask()"
      >
        <svg viewBox="0 0 24 24" aria-hidden="true"><path [attr.d]="bin" /></svg>
      </button>
    }
  `,
  styleUrl: './delete-conversation.component.css',
})
export class DeleteConversationComponent {
  @Input({ required: true }) item!: ConversationSummary;

  readonly bin = ICONS.bin;
  asks = false;
  busy = false;
  failed = false;

  private readonly list = inject(ConversationListService);
  private readonly host: HTMLElement = inject<ElementRef<HTMLElement>>(ElementRef).nativeElement;

  ask(): void {
    this.asks = true;
    this.failed = false;
    this.focus('delete-no');
  }

  cancel(): void {
    if (this.busy) return;
    this.asks = false;
    this.focus('delete');
  }

  delete(): void {
    if (this.busy) return;
    this.busy = true;
    this.failed = false;
    this.list.delete(this.item.conversation_id).subscribe({
      // Before the line goes: the focus moves to the line beside it, or to the head of the list.
      complete: () => {
        const line = this.host.closest('li');
        const beside = line?.nextElementSibling ?? line?.previousElementSibling;
        const next = beside
          ? beside.querySelector<HTMLElement>('[data-testid="delete"]')
          : line?.closest('nav, section')?.querySelector<HTMLElement>('h2');
        next?.focus();
      },
      error: () => {
        this.busy = false;
        this.failed = true;
      },
    });
  }

  /** After the control is on the screen. */
  private focus(id: string): void {
    setTimeout(() => this.host.querySelector<HTMLElement>(`[data-testid="${id}"]`)?.focus());
  }
}

@NgModule({
  declarations: [DeleteConversationComponent],
  imports: [CommonModule],
  exports: [DeleteConversationComponent],
})
export class DeleteConversationModule {}
