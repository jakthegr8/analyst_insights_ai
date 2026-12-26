import { Component, EventEmitter, inject, Input, OnDestroy, Output } from '@angular/core';
import { Subscription } from 'rxjs';

import { ListenProblem, SpeechService } from '../../core/speech.service';

const PROBLEMS: Record<ListenProblem, string> = {
  again: 'The speech service did not answer. Press the microphone and say it again.',
  blocked: 'The microphone is blocked for this site.',
  no_language: 'This browser cannot recognise speech on this device.',
  no_service: 'Speech recognition does not work in this browser.',
  failed: 'The microphone heard nothing that it could write.',
};

/**
 * The microphone button: the words of one spoken phrase. The screen puts them in its field,
 * and the user sends them. With no way to recognise speech there is no button. While it
 * listens, the button shows a square and stops the microphone. Its name tells the state ("Stop
 * listening"), so it has no pressed state beside it: a screen reader would hear "Stop listening,
 * pressed". The button "Read aloud" follows the same rule.
 */
@Component({
  selector: 'aia-mic',
  standalone: false,
  template: `
    @if (speech.canListen) {
      <button
        type="button"
        class="voice icon"
        data-testid="mic"
        [class.on]="listening"
        [attr.aria-label]="listening ? 'Stop listening' : label"
        [title]="listening ? 'Stop listening' : label"
        (click)="toggle()"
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
  /** The words of a phrase that the microphone heard. */
  @Output() readonly heard = new EventEmitter<string>();
  /** The microphone starts to listen (true), and stops (false). */
  @Output() readonly listens = new EventEmitter<boolean>();

  readonly speech = inject(SpeechService);
  listening = false;
  /** A problem, or that the words are being written. */
  note = '';

  private hearing = Subscription.EMPTY;

  ngOnDestroy(): void {
    this.hearing.unsubscribe();
  }

  toggle(): void {
    // What was recorded until now is kept: `listen` gives its words.
    if (this.listening && this.speech.finish()) return;
    this.hearing.unsubscribe();
    this.note = '';
    if (this.listening) {
      this.show(false);
      return;
    }
    this.show(true);
    const writing = () => {
      this.show(false);
      this.note = 'Writing…';
    };
    this.hearing = this.speech.listen(writing).subscribe({
      next: (words) => this.heard.emit(words),
      error: (problem: ListenProblem) => {
        this.show(false);
        this.note = PROBLEMS[problem];
      },
      complete: () => {
        this.show(false);
        this.note = '';
      },
    });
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
        [class.on]="reading"
        (click)="toggle()"
      >
        {{ reading ? 'Stop reading' : 'Read aloud' }}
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
