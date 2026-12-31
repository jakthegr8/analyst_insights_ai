import { HttpErrorResponse } from '@angular/common/http';
import {
  Component,
  ElementRef,
  inject,
  Input,
  OnChanges,
  OnDestroy,
  SimpleChanges,
  ViewChild,
} from '@angular/core';
import { Subscription } from 'rxjs';

import { ApiService } from '../core/api.service';
import { ICONS } from '../core/chat-frame/icons';
import { clock, fileMessageOf } from './note-words';

/** The player of a recording. The session cookie guards the file, so the page fetches it. */
@Component({
  selector: 'aia-sound',
  standalone: false,
  template: `
    @if (problem) {
      <div role="alert" data-testid="sound-failed">
        <p class="problem">{{ problem }}</p>
        <button type="button" class="button" (click)="load()">Try again</button>
      </div>
    } @else {
      <audio
        #sound
        hidden
        preload="metadata"
        [attr.src]="url"
        (loadedmetadata)="measure()"
        (timeupdate)="follow()"
        (seeked)="follow()"
        (play)="playing = true"
        (pause)="playing = false"
        (error)="broken()"
      ></audio>
      <div class="row" data-testid="sound">
        <button
          type="button"
          class="button main"
          data-testid="sound-play"
          [attr.aria-disabled]="!ready"
          (click)="toggle()"
        >
          <svg class="icon" viewBox="0 0 24 24" aria-hidden="true">
            <path [attr.d]="playing ? icons.pause : icons.play" />
          </svg>
          {{ playing ? 'Pause' : 'Play' }}
        </button>
        <input
          type="range"
          min="0"
          step="1"
          aria-label="Place in the recording, in seconds"
          data-testid="sound-place"
          [max]="length"
          [disabled]="!ready"
          [attr.aria-valuetext]="clock(time)"
          [ngModel]="time"
          (ngModelChange)="move($event)"
        />
        <span class="time" data-testid="sound-time">{{ clock(time) }} of {{ clock(length) }}</span>
      </div>
      @if (!url) {
        <p class="note aia-wait" role="status">Loading the sound…</p>
      }
    }
  `,
  styleUrls: ['../shared/report-viewer/screen.css', './notes.css'],
  styles: `
    :host {
      display: block;
      margin-bottom: 24px;
    }
    input {
      flex: 1 1 200px;
      min-width: 0;
      accent-color: var(--aia-brand);
    }
    .time {
      font-variant-numeric: tabular-nums;
    }
  `,
})
export class SoundComponent implements OnChanges, OnDestroy {
  private readonly api = inject(ApiService);

  @Input({ required: true }) noteId!: string;
  /** The length that the server measured: the file of a browser recorder does not hold it. */
  @Input() seconds: number | null = null;
  /** The place where the sound stands at first. */
  @Input() start = 0;

  @ViewChild('sound') private sound?: ElementRef<HTMLAudioElement>;

  readonly icons = ICONS;
  readonly clock = clock;
  url: string | null = null;
  problem = '';
  playing = false;
  /** The sound can be moved to a place. */
  ready = false;
  time = 0;
  length = 0;
  private loading = Subscription.EMPTY;
  /** The browser looks for the end of a file that does not say its length. */
  private measuring = false;

  ngOnChanges(changes: SimpleChanges): void {
    this.length = this.seconds ?? this.length;
    if (changes['noteId']) this.load();
    if (changes['start']) this.move(this.start);
  }

  ngOnDestroy(): void {
    this.drop();
  }

  load(): void {
    this.drop();
    this.problem = '';
    this.loading = this.api.getNoteFile(this.noteId).subscribe({
      next: (file) => (this.url = URL.createObjectURL(file)),
      error: async (error: HttpErrorResponse) => (this.problem = await fileMessageOf(error)),
    });
  }

  /**
   * A recorder writes no length, and the browser then moves to no place. A move far after the end
   * makes it read the file to its end. After it, each place works.
   */
  measure(): void {
    const sound = this.sound!.nativeElement;
    if (Number.isFinite(sound.duration)) return this.settle();
    this.measuring = true;
    sound.currentTime = Number.MAX_SAFE_INTEGER;
  }

  follow(): void {
    if (this.measuring) return this.settle();
    if (this.ready) this.time = this.sound!.nativeElement.currentTime;
  }

  toggle(): void {
    if (!this.ready) return;
    if (this.playing) this.sound?.nativeElement.pause();
    else this.play();
  }

  /** Plays from here, or from a place. */
  play(from?: number): void {
    if (from !== undefined) this.move(from);
    if (this.ready) this.sound?.nativeElement.play().catch(() => (this.playing = false));
  }

  move(to: number): void {
    this.time = Math.max(0, Number(to));
    if (this.ready && this.sound) this.sound.nativeElement.currentTime = this.time;
  }

  broken(): void {
    // The element says so for an empty address too.
    if (this.url) this.problem = 'This browser cannot play the sound.';
  }

  private settle(): void {
    const { duration } = this.sound!.nativeElement;
    this.measuring = false;
    this.ready = true;
    if (!this.seconds && Number.isFinite(duration)) this.length = duration;
    this.move(this.time);
  }

  private drop(): void {
    this.loading.unsubscribe();
    if (this.url) URL.revokeObjectURL(this.url);
    this.url = null;
    this.ready = this.playing = this.measuring = false;
  }
}
