import {
  Component,
  ElementRef,
  EventEmitter,
  HostListener,
  inject,
  Input,
  NgZone,
  OnChanges,
  OnDestroy,
  Output,
  SimpleChanges,
  ViewChild,
} from '@angular/core';
import { NgxExtendedPdfViewerService } from 'ngx-extended-pdf-viewer';
import { Observable, ReplaySubject, Subscription } from 'rxjs';

import { ReportFilesService } from '../../core/report-files.service';

/**
 * A request for the file of a report that a screen starts before the viewer is on the page.
 * The viewer takes its reply once. After that nothing here holds the file.
 */
export class StartedFile {
  private reply: ReplaySubject<Blob> | null;
  private readonly loading: Subscription;

  constructor(
    private readonly documentId: string,
    request: Observable<Blob>,
  ) {
    const reply = new ReplaySubject<Blob>(1);
    this.reply = reply;
    // The request starts here. An error waits in `reply` for the viewer, which shows it.
    this.loading = request.subscribe(reply);
  }

  /** The reply, for the first caller that wants the file of this report. Otherwise `null`. */
  take(documentId: string): Observable<Blob> | null {
    if (documentId !== this.documentId) return null;
    const reply = this.reply;
    this.reply = null;
    return reply;
  }

  /** Ends the request, so the browser stops the download. A reply that came is dropped. */
  cancel(): void {
    this.loading.unsubscribe();
    this.reply = null;
  }
}

/** The words of one part of the search below. */
const PART = 8;

/**
 * The search for a cited text. The text of a passage and the text layer of the file have the same
 * letters and digits, but not always the same spaces, bullets, signs and order of columns. So
 * only letters and digits count, and each part of some words is found by itself.
 * shortcut: a part that also stands elsewhere in the file is marked there too. Search the cited
 * pages only when users ask about such a mark.
 */
export function searchFor(quote: string): RegExp | null {
  const words = quote.normalize('NFKD').match(/[a-z0-9]+/gi) ?? [];
  const parts: string[][] = [];
  for (let at = 0; at < words.length; at += PART) parts.push(words.slice(at, at + PART));
  // A short rest is common text: it is found with the part before it only.
  if (parts.length > 1 && parts[parts.length - 1].length < PART / 2) {
    const rest = parts.pop()!;
    parts[parts.length - 1].push(...rest);
  }
  if (!parts.length) return null;
  const between = '[\\W_]*';
  const found = parts.map((part) => [...part.join('')].join(between));
  // The part goes on to the next word, so parts in a row show as one mark.
  return new RegExp(found.length > 1 ? found.join(`${between}|`) : `\\b${found[0]}\\b`, 'i');
}

/**
 * The library goes to the page a second time 100 ms after it opened the file, and takes the page that
 * it shows by then. A mark at the end of page 1 shows page 2 too: with the mark set before that jump,
 * the view went to the top of page 2 and the mark was out of sight (19 of 20 opens, 2026-12-28).
 * shortcut: a fixed wait, because the library reports no event for that jump.
 */
const OPEN_JUMP_MS = 150;

/** The PDF of a report, opened at a page, with a cited text marked in it. */
@Component({
  selector: 'aia-report-viewer',
  standalone: false,
  templateUrl: './report-viewer.component.html',
  styleUrls: ['./screen.css', './report-viewer.component.css'],
})
export class ReportViewerComponent implements OnChanges, OnDestroy {
  private readonly files = inject(ReportFilesService);
  private readonly pdf = inject(NgxExtendedPdfViewerService);
  private readonly zone = inject(NgZone);

  @Input({ required: true }) document_id!: string;
  @Input() page = 1;
  /** The cited text to mark, or `null`. */
  @Input() highlight: string | null = null;
  /** The request that the screen started for this report. Without it the viewer asks itself. */
  @Input() startedFile: StartedFile | null = null;
  /** What the heading says. */
  @Input() name = 'Report view';
  /** Reads the file of a PDF that is no report. */
  @Input() read: ((id: string) => Observable<Blob>) | null = null;
  @Output() readonly pageChange = new EventEmitter<number>();

  file: Blob | null = null;
  failed = false;
  /** 0 until the pages are loaded. */
  pageCount = 0;
  /** The cited text was found. A page that is a picture has no text. */
  marked = false;
  /** The viewer fills the window, as a dialog. */
  full = false;

  @ViewChild('box', { static: true }) private box!: ElementRef<HTMLDialogElement>;
  @ViewChild('sizeButton', { static: true }) private sizeButton!: ElementRef<HTMLButtonElement>;

  private loading = Subscription.EMPTY;
  private marking?: ReturnType<typeof setTimeout>;

  ngOnChanges(changes: SimpleChanges): void {
    if (changes['document_id']) {
      this.load();
    } else if (changes['highlight']) {
      this.mark();
    }
  }

  ngOnDestroy(): void {
    this.loading.unsubscribe();
    clearTimeout(this.marking);
  }

  load(): void {
    this.loading.unsubscribe();
    this.file = null;
    this.failed = false;
    this.pageCount = 0;
    // A started request serves the first load of its report only: "Try again" and a load of
    // another report ask the server again, which decides each time that a file is shown.
    const reply =
      this.startedFile?.take(this.document_id) ??
      (this.read ?? ((id: string) => this.files.get(id)))(this.document_id);
    this.loading = reply.subscribe({
      next: (file) => (this.file = file),
      error: () => (this.failed = true),
    });
  }

  /** The library reports the pages outside the zone of Angular: the wait ends at once. */
  loaded(pageCount: number): void {
    this.zone.run(() => {
      this.pageCount = pageCount;
      if (this.page > pageCount) this.show(pageCount);
      if (this.highlight) this.mark(OPEN_JUMP_MS);
    });
  }

  show(page: number | undefined): void {
    // Before the pages are loaded the library reports page 1, whatever page was asked for.
    // A page button at the end of the report is `aria-disabled`: its press asks for no page.
    if (page && page <= this.pageCount && page !== this.page) this.pageChange.emit(page);
  }

  openFull(): void {
    const box = this.box.nativeElement;
    box.open = false; // an open box cannot become a dialog
    box.showModal();
    this.full = true;
  }

  /**
   * The button, Escape, and the `close` event of a dialog that the browser closed by itself.
   * Escape has a listener of its own: the PDF library stops the key before the browser acts on it.
   */
  @HostListener('document:keydown.escape')
  leaveFull(): void {
    if (!this.full) return;
    this.full = false;
    const box = this.box.nativeElement;
    if (box.open) box.close();
    box.open = true;
    this.sizeButton.nativeElement.focus({ preventScroll: true });
  }

  /** The library reports the matches outside the zone of Angular: the note shows at once. */
  found(total: number): void {
    this.zone.run(() => (this.marked = total > 0));
  }

  /** Marks the cited text after the viewer has moved to the page: the search starts there. */
  mark(wait = 0): void {
    clearTimeout(this.marking);
    this.marked = false;
    this.marking = setTimeout(() => {
      if (this.pageCount) {
        this.pdf.find(searchFor(this.highlight ?? '') ?? '', { highlightAll: true });
      }
    }, wait);
  }
}
