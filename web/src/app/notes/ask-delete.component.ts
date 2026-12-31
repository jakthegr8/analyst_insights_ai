import { HttpErrorResponse } from '@angular/common/http';
import {
  Component,
  ElementRef,
  EventEmitter,
  HostListener,
  Input,
  Output,
  ViewChild,
} from '@angular/core';
import { Observable } from 'rxjs';

import { messageOf } from './note-words';

let dialogs = 0;

/** The question before something is deleted. Its content says what goes with it. */
@Component({
  selector: 'aia-ask-delete',
  standalone: false,
  template: `
    <dialog #box data-testid="delete-dialog" [attr.aria-labelledby]="id">
      <h2 class="part" [id]="id">{{ heading }}</h2>
      <ng-content></ng-content>
      @if (problem) {
        <p class="problem" role="alert" data-testid="delete-problem">{{ problem }}</p>
      }
      <div class="row">
        <button
          type="button"
          class="button main"
          data-testid="delete-yes"
          [attr.aria-busy]="busy"
          (click)="delete()"
        >
          {{ yes }}
        </button>
        <button #no type="button" class="button" data-testid="delete-no" (click)="close()">
          Keep it
        </button>
      </div>
    </dialog>
  `,
  styleUrls: ['../shared/report-viewer/screen.css', './notes.css'],
})
export class AskDeleteComponent {
  @Input({ required: true }) heading = '';
  @Input() yes = 'Delete';
  @Input({ required: true }) action!: () => Observable<void>;
  @Output() readonly deleted = new EventEmitter<void>();

  @ViewChild('box', { static: true }) private box!: ElementRef<HTMLDialogElement>;
  @ViewChild('no', { static: true }) private no!: ElementRef<HTMLButtonElement>;

  readonly id = `ask-delete-${(dialogs += 1)}`;
  busy = false;
  problem = '';

  open(): void {
    this.problem = '';
    this.box.nativeElement.showModal();
    this.no.nativeElement.focus();
  }

  /** The browser gives the focus back to the control that opened the dialog. */
  // The PDF library stops the key before the browser acts on it, so Escape has a listener here.
  @HostListener('document:keydown.escape')
  close(): void {
    if (!this.busy && this.box.nativeElement.open) this.box.nativeElement.close();
  }

  delete(): void {
    if (this.busy) return;
    this.busy = true;
    this.problem = '';
    this.action().subscribe({
      next: () => undefined,
      error: (error: HttpErrorResponse) => {
        this.busy = false;
        this.problem = messageOf(error);
      },
      complete: () => {
        this.busy = false;
        this.close();
        this.deleted.emit();
      },
    });
  }
}
