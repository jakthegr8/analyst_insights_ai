import {
  Component,
  ElementRef,
  EventEmitter,
  inject,
  Input,
  OnChanges,
  OnDestroy,
  OnInit,
  Output,
  SimpleChanges,
  ViewChild,
} from '@angular/core';
import { catchError, map, of, Subject, Subscription, switchMap, timer } from 'rxjs';

import { ApiService } from '../../core/api.service';
import { CompanyOption, Suggestion } from '../../core/api.types';

/** What the user asks: the text, and the starter or follow-up that it came from, if any. */
export interface AskEvent {
  text: string;
  suggestion_id?: string;
}

let boxes = 0;
/** The marks that end a sentence or a part of it, at the end of a word. */
const END_MARKS = /[?!.,;:]+$/;
const CUT = 'The text was cut at 2,000 characters.';
const WAIT = 'Wait until this answer ends, then ask.';

/**
 * The question box: a text area of up to 2,000 characters with a counter, the company
 * type-ahead and the starter chips.
 */
@Component({
  selector: 'aia-ask-box',
  standalone: false,
  templateUrl: './ask-box.component.html',
  styleUrl: './ask-box.component.css',
})
export class AskBoxComponent implements OnInit, OnChanges, OnDestroy {
  @Input() placeholder = '';
  @Input() starters: Suggestion[] = [];
  @Input() busy = false;
  /** The server asked to wait: no question can be sent now. */
  @Input() held = false;
  /** A question that the server refused: it goes back into the box. */
  @Input() returned = '';
  @Output() readonly ask = new EventEmitter<AskEvent>();

  @ViewChild('box', { static: true }) box!: ElementRef<HTMLTextAreaElement>;

  readonly id = `ask-box-${(boxes += 1)}`;
  readonly max = 2000;
  text = '';
  companies: CompanyOption[] = [];
  /** The place of the company that Enter takes. -1: none, and Enter asks. */
  chosen = -1;
  /** The microphone listens: the box says so, and shows a sound wave. */
  listening = false;
  /** Why the box did not do what the user expects. */
  note = '';
  // shortcut: the bars are a fixed animation and do not follow the voice, read the level of the
  // microphone stream with an AnalyserNode when a real level is wanted.
  readonly bars = Array.from({ length: 64 });

  /** The microphone wrote a part of the question. */
  private spoken = false;
  private readonly api = inject(ApiService);
  private readonly word = new Subject<string>();
  private lookup?: Subscription;

  ngOnInit(): void {
    this.lookup = this.word
      .pipe(
        switchMap((word) =>
          word.length < 2
            ? of([])
            : timer(200).pipe(
                switchMap(() => this.api.searchCompanies(word)),
                map((list) => list.items),
                // A question can be asked without the type-ahead.
                catchError(() => of([])),
              ),
        ),
      )
      .subscribe((companies) => {
        this.companies = companies;
        this.chosen = -1;
      });
  }

  ngOnChanges(changes: SimpleChanges): void {
    if (changes['busy'] && this.note === WAIT) this.note = '';
    if (changes['returned'] && this.returned) this.text ||= this.returned;
  }

  ngOnDestroy(): void {
    this.lookup?.unsubscribe();
  }

  typed(event: Event): void {
    if ((event as InputEvent).inputType !== 'insertFromPaste') this.note = '';
    // "upside on ZZRL?": the mark at the end is not part of the name.
    this.word.next(this.lastWord().replace(END_MARKS, ''));
  }

  /** The field cuts a long text without a word. */
  paste(event: ClipboardEvent): void {
    const { value, selectionStart, selectionEnd } = this.box.nativeElement;
    const added = event.clipboardData?.getData('text').replace(/\r\n/g, '\n') ?? '';
    const length = value.length - (selectionEnd - selectionStart) + added.length;
    this.note = length > this.max ? CUT : '';
  }

  close(): void {
    this.companies = [];
    this.chosen = -1;
    this.word.next('');
  }

  key(event: KeyboardEvent): void {
    if (event.isComposing) return;
    const count = this.companies.length;
    if (event.key === 'Enter' && !event.shiftKey) {
      if (this.chosen >= 0) this.take(this.companies[this.chosen]);
      else this.send();
    } else if (count && event.key === 'ArrowDown') {
      this.chosen = (this.chosen + 1) % count;
    } else if (count && event.key === 'ArrowUp') {
      this.chosen = this.chosen <= 0 ? count - 1 : this.chosen - 1;
    } else if (event.key === 'Escape') {
      if (count) this.close();
      else this.leave();
    } else {
      return;
    }
    event.preventDefault();
  }

  /** Puts the company in the place of the typed words that name it. */
  take(company: CompanyOption): void {
    const box = this.box.nativeElement;
    const end = box.selectionStart;
    const typed = this.lastWord();
    const start = this.startOf(company, end - typed.length);
    // A mark at the end of the typed word stays after the name.
    const name = `${company.name} (${company.ticker})${END_MARKS.exec(typed)?.[0] ?? ''} `;
    const text = this.text.slice(0, start) + name + this.text.slice(end).trimStart();
    this.close();
    if (text.length > this.max) return;
    this.text = text;
    box.value = text;
    box.setSelectionRange(start + name.length, start + name.length);
  }

  /** Spoken words join what the box holds. The user reads them, then sends them. */
  heard(words: string): void {
    const text = [this.text.trim(), words].filter(Boolean).join(' ');
    this.note = text.length > this.max ? CUT : '';
    this.text = text.slice(0, this.max);
    this.spoken = true;
    this.box.nativeElement.focus();
  }

  send(): void {
    const text = this.text.trim();
    if (text && this.busy) this.note = WAIT;
    if (!text || this.busy || this.held) return;
    this.text = this.note = '';
    this.close();
    this.ask.emit({ text });
    // A user who speaks goes on with the keys of the voice. One who types stays in the box.
    if (this.spoken) this.leave();
    this.spoken = false;
  }

  start(starter: Suggestion): void {
    if (this.busy || this.held) return;
    this.ask.emit({ text: starter.text, suggestion_id: starter.suggestion_id });
  }

  /** The focus goes to the screen: the keys Space and R then do not type (voice.components.ts). */
  private leave(): void {
    document.querySelector('main')?.focus({ preventScroll: true });
  }

  /** Where the typed words that belong to the company start. `start` is the start of the last one. */
  private startOf(company: CompanyOption, start: number): number {
    const plain = (word: string) => word.toLowerCase().replace(/[().]/g, '');
    const words = `${company.name} ${company.ticker}`.split(/\s+/);
    for (let at = start; ; ) {
      const typed = /(\S+)\s+\(?$/.exec(this.text.slice(0, at));
      const known = typed && words.find((word) => plain(word) === plain(typed[1]));
      if (!known) return start;
      at = typed.index;
      // "risks of San": the "of" of "Bank of San" belongs to the question.
      if (!/^[a-z]/.test(known)) start = at;
    }
  }

  private lastWord(): string {
    const box = this.box.nativeElement;
    return /[^\s(]{1,60}$/.exec(box.value.slice(0, box.selectionStart))?.[0] ?? '';
  }
}
