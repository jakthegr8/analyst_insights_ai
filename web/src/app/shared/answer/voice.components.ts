import {
  Component,
  ElementRef,
  EventEmitter,
  HostListener,
  inject,
  Input,
  OnDestroy,
  Output,
  ViewChild,
} from '@angular/core';
import { Subscription } from 'rxjs';

import { ICONS } from '../../core/chat-frame/icons';
import { SingleKeysService } from '../../core/single-keys.service';
import { ListenProblem, SpeechService } from '../../core/speech.service';

const PROBLEMS: Record<ListenProblem, string> = {
  again: 'The speech service did not answer. Press the microphone and say it again.',
  blocked: 'The microphone is blocked for this site.',
  no_language: 'This browser cannot recognise speech on this device.',
  no_service: 'Speech recognition does not work in this browser.',
  failed: 'The microphone heard nothing that it could write.',
};

/** A press as short as a click holds no word. */
const SHORTEST_MS = 300;

/**
 * Space scrolls the part that the user reached with Tab. A click in a part gives it the focus
 * too, but no ring (read-keys.component.ts): there the key stays with the microphone.
 */
function scrolls(at: HTMLElement): boolean {
  const clicked = document.documentElement.hasAttribute('data-no-ring');
  return !clicked && at.tabIndex === 0 && at.scrollHeight > at.clientHeight;
}

/**
 * The microphone button: it listens while the user holds it, or holds the Space key, and gives the
 * words when the user lets go. The screen puts them in its field, and the user sends them. With no
 * way to recognise speech there is no button.
 *
 * A click that no pointer made comes from a tool such as a screen reader, which cannot hold a
 * button: it listens for one phrase, and a second click stops it. While it listens, the button
 * shows a square. Its name tells the state ("Stop listening"), so it has no pressed state beside
 * it: a screen reader would hear "Stop listening, pressed". The button "Read aloud" follows the
 * same rule.
 */
@Component({
  selector: 'aia-mic',
  standalone: false,
  template: `
    @if (speech.canListen) {
      <button
        #button
        type="button"
        class="voice icon"
        data-testid="mic"
        aria-keyshortcuts="Space"
        [class.on]="listening"
        [attr.aria-label]="listening ? 'Stop listening' : label"
        [title]="
          listening ? 'Stop listening' : keys.on ? 'Hold to speak, or hold Space' : 'Hold to speak'
        "
        (pointerdown)="$event.button || press()"
        (click)="$event.detail || toggle()"
      >
        <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true">
          @if (listening) {
            <rect x="6" y="6" width="12" height="12" />
          } @else {
            <path d="M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3z" />
            <path d="M5 12a7 7 0 0 0 6 6.92V22h2v-3.08A7 7 0 0 0 19 12h-2a5 5 0 0 1-10 0z" />
          }
        </svg>
      </button>
      <span
        class="said"
        role="status"
        data-testid="mic-status"
        [class.unseen]="quiet && listening"
        >{{
        listening ? 'Listening…' : note
      }}</span>
    }
  `,
  styleUrl: './voice.components.css',
})
export class MicComponent implements OnDestroy {
  /** What the button is for: its name for a screen reader. */
  @Input() label = 'Speak your question';
  /**
   * True: the screen itself shows that the microphone listens. The note "Listening…" is then
   * for a screen reader only. A problem shows in the note as before.
   */
  @Input() quiet = false;
  /** The words that the microphone heard. */
  @Output() readonly heard = new EventEmitter<string>();
  /** The microphone starts to listen (true), and stops (false). */
  @Output() readonly listens = new EventEmitter<boolean>();
  @ViewChild('button') button?: ElementRef<HTMLButtonElement>;

  readonly speech = inject(SpeechService);
  readonly keys = inject(SingleKeysService);
  listening = false;
  /** A problem, or that the words are being written. */
  note = '';

  /** When the press that lasts now started, by the clock of the page. */
  private since: number | null = null;
  /** The key that holds the button. */
  private key = '';
  /** The last start of the microphone. */
  private starts = 0;
  private last = Subscription.EMPTY;
  private readonly hearing = new Subscription();

  ngOnDestroy(): void {
    this.hearing.unsubscribe();
  }

  /**
   * Space holds the button from anywhere on the screen, and Enter does while the button has the
   * focus. A key that types, or that works another control, stays with that field or control.
   */
  @HostListener('document:keydown', ['$event'])
  keyDown(event: KeyboardEvent): void {
    const button = this.button?.nativeElement;
    const at = event.target as HTMLElement;
    if (!button || !(event.key === ' ' || (event.key === 'Enter' && at === button))) return;
    // The key repeats while it is held: it neither scrolls the page nor types.
    if (event.key === this.key) return event.preventDefault();
    if (event.defaultPrevented || event.isComposing || event.repeat) return;
    if (event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
    // No question starts with a space: in the empty field of the microphone the key is free.
    const field = at.closest<HTMLInputElement>('input, textarea, select, [contenteditable]');
    if (field && (field.value || field.form !== button.form)) return;
    if (at !== button && (!this.keys.on || at.closest('button, summary') || scrolls(at))) return;
    // Hidden, or under the full window of a report.
    if (!button.getClientRects().length || document.querySelector('dialog:modal')) return;
    event.preventDefault();
    this.key = event.key;
    this.press();
  }

  @HostListener('document:keyup', ['$event'])
  keyUp(event: KeyboardEvent): void {
    if (!this.key || event.key !== this.key) return;
    event.preventDefault();
    this.release();
  }

  press(): void {
    if (this.listening) return this.toggle();
    this.since = performance.now();
    this.start(true);
  }

  /** The user lets go, also beside the button. Another window can take the end of a press. */
  @HostListener('window:pointerup')
  @HostListener('window:pointercancel')
  @HostListener('window:blur')
  release(): void {
    const { since } = this;
    this.since = null;
    this.key = '';
    if (since === null || !this.listening) return;
    if (performance.now() - since >= SHORTEST_MS && this.speech.finish()) return;
    this.last.unsubscribe();
    this.show(false);
    this.note = 'Keep it pressed while you speak.';
  }

  toggle(): void {
    if (!this.listening) return this.start(false);
    // What was recorded until now is kept: `listen` gives its words.
    if (this.speech.finish()) return;
    this.last.unsubscribe();
    this.show(false);
  }

  private start(held: boolean): void {
    this.note = '';
    this.show(true);
    // The words of one press can still come while the next press listens.
    const no = (this.starts += 1);
    const end = (note: string) => {
      if (no !== this.starts) return;
      this.show(false);
      this.note = note;
    };
    this.last = this.speech
      .listen(() => end('Writing…'), held)
      .subscribe({
        next: (words) => this.heard.emit(words),
        error: (problem: ListenProblem) => end(PROBLEMS[problem]),
        complete: () => end(''),
      });
    this.hearing.add(this.last);
  }

  private show(listening: boolean): void {
    if (listening === this.listening) return;
    this.listening = listening;
    this.listens.emit(listening);
  }
}

/** The button that reads a text aloud, and stops the reading. */
@Component({
  selector: 'aia-read-aloud',
  standalone: false,
  template: `
    @if (speech.canRead && text.trim()) {
      <button
        type="button"
        class="voice"
        data-testid="read-aloud"
        aria-keyshortcuts="R"
        [title]="small ? (reading ? 'Stop reading' : 'Read aloud') + ' (key: R)' : 'Key: R'"
        [class.on]="reading"
        [class.tool]="small"
        (click)="toggle()"
      >
        @if (small) {
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <path [attr.d]="reading ? 'M7 7h10v10H7z' : icons.sound" />
          </svg>
        }
        <span [class.visually-hidden]="small">{{ reading ? 'Stop reading' : 'Read aloud' }}</span>
      </button>
      @if (noVoice) {
        <span class="said" role="status" data-testid="read-aloud-status">
          This device has no voice to read with.
        </span>
      }
    }
  `,
  styleUrl: './voice.components.css',
})
export class ReadAloudComponent implements OnDestroy {
  @Input() text = '';
  /** An icon with no frame, for the foot of an answer. */
  @Input() small = false;

  readonly icons = ICONS;
  readonly speech = inject(SpeechService);
  noVoice = false;
  reading = false;

  private readonly watch = this.speech.reading$.subscribe((by) => (this.reading = by === this));

  ngOnDestroy(): void {
    if (this.reading) this.speech.stop();
    this.watch.unsubscribe();
  }

  toggle(): void {
    this.noVoice = false;
    if (this.reading) this.speech.stop();
    else this.speech.read(this.text, this, () => (this.noVoice = true));
  }
}
