import { HttpErrorResponse } from '@angular/common/http';
import {
  Component,
  ElementRef,
  HostListener,
  inject,
  OnDestroy,
  OnInit,
  ViewChild,
} from '@angular/core';
import { ActivatedRoute, Router } from '@angular/router';
import { Subscription } from 'rxjs';

import { ApiService } from '../core/api.service';
import { NoteLimits } from '../core/api.types';
import { ICONS } from '../core/chat-frame/icons';
import { SessionService } from '../core/session.service';
import { NoteFieldsComponent } from './note-fields.component';
import { PICTURE, pictureAsPdf, soundOf, transcriptText, VIDEO, VIDEO_MB } from './convert';
import { clock, counted, messageOf } from './note-words';
import { lengthOf, Recorder } from './recorder';

type Source = 'typed' | 'pdf' | 'recording';

/** A new note: a text or a transcript, a PDF or a picture, a recording or a video. */
@Component({
  selector: 'aia-note-new',
  standalone: false,
  templateUrl: './note-new.component.html',
  styleUrls: ['../shared/report-viewer/screen.css', './notes.css', './note-new.component.css'],
})
export class NoteNewComponent implements OnInit, OnDestroy {
  private readonly api = inject(ApiService);
  private readonly router = inject(Router);
  private readonly route = inject(ActivatedRoute);
  readonly session = inject(SessionService);

  readonly icons = ICONS;
  readonly clock = clock;
  readonly recorderWorks = Recorder.works;

  limits: NoteLimits | null = null;
  failed = false;

  source: Source = 'typed';
  text = '';
  /** The chosen file of each kind: another choice of the kind keeps it. */
  files: { pdf: File | null; recording: File | null } = { pdf: null, recording: null };
  /** The length of the sound, when it is known. */
  soundSeconds: number | null = null;
  /** The people in the recording agreed to it. */
  agreed = false;
  recorder: Recorder | null = null;
  /** The browser asks the user for the microphone. */
  asking = false;
  /** The browser makes a PDF of a picture, or takes the sound out of a video. */
  converting = false;
  /** A file is over the box. */
  over = false;

  saving = false;
  /** What is wrong with the file, and what is wrong with the note. */
  fileProblem = '';
  problem = '';

  @ViewChild(NoteFieldsComponent) private fields?: NoteFieldsComponent;
  @ViewChild('pdfField') private pdfField?: ElementRef<HTMLInputElement>;
  @ViewChild('transcriptField') private transcriptField?: ElementRef<HTMLInputElement>;
  @ViewChild('soundField') private soundField?: ElementRef<HTMLInputElement>;

  private saved = false;
  private loading = Subscription.EMPTY;

  ngOnInit(): void {
    if (this.route.snapshot.queryParamMap.get('add') === 'pdf') this.source = 'pdf';
    this.load();
  }

  ngOnDestroy(): void {
    this.loading.unsubscribe();
    this.recorder?.close();
  }

  load(): void {
    this.failed = false;
    this.loading = this.api.listNotes().subscribe({
      next: ({ limits }) => (this.limits = limits),
      error: () => (this.failed = true),
    });
  }

  get choices(): { source: Source; text: string }[] {
    const choices: { source: Source; text: string }[] = [
      { source: 'typed', text: 'Write or add a transcript' },
      { source: 'pdf', text: 'Add a PDF or a picture' },
      { source: 'recording', text: 'Record, or add sound or video' },
    ];
    // 0 minutes: the server has no service that writes the words of a recording.
    return this.limits?.recording_minutes ? choices : choices.slice(0, 2);
  }

  choose(source: Source): void {
    this.source = source;
    this.fileProblem = this.problem = '';
  }

  /** How many more of this kind the account may add on this UTC day. */
  get left(): number {
    const { limits } = this;
    if (!limits) return 0;
    if (this.source === 'typed') return limits.typed_a_day - limits.typed_today;
    if (this.source === 'pdf') return limits.pdf_a_day - limits.pdf_today;
    return limits.recordings_a_day - limits.recordings_today;
  }

  get leftText(): string {
    const [one, more] =
      this.source === 'pdf' ? ['file', 'files'] : ['recording', 'recordings'];
    if (this.left > 0) return `You can add ${this.left} more ${this.left === 1 ? one : more} today.`;
    return `The limit of today is reached. You can add a ${one} again after 00:00 UTC.`;
  }

  get length(): string {
    const minutes = this.limits?.recording_minutes ?? 0;
    return minutes % 60 ? counted(minutes, 'minute') : counted(minutes / 60, 'hour');
  }

  size(file: File): string {
    const mb = file.size / 1024 / 1024;
    return mb < 0.1 ? 'under 0.1 MB' : `${mb.toFixed(1)} MB`;
  }

  /** The words go under those that are there: a second file takes nothing away. */
  async pickTranscript(file: File | null | undefined): Promise<void> {
    if (this.transcriptField) this.transcriptField.nativeElement.value = '';
    if (!file || !this.limits) return;
    this.fileProblem = this.problem = '';
    if (!/\.(txt|vtt|srt)$/i.test(file.name)) {
      this.fileProblem = `${file.name} is no transcript in the form TXT, VTT or SRT.`;
    } else if (file.size > 5 * 1024 * 1024) {
      this.fileProblem = `${file.name} has ${this.size(file)}. The limit is 5 MB.`;
    }
    if (this.fileProblem) return;
    const words = transcriptText(file.name, await file.text());
    if (!words) {
      this.fileProblem = `${file.name} holds no words.`;
      return;
    }
    this.text = [this.text.trim(), words].filter(Boolean).join('\n\n');
    this.nameBy(file);
  }

  async pickPage(file: File | null | undefined): Promise<void> {
    this.over = false;
    if (!file || this.converting) return;
    if (!PICTURE.test(file.name) && !file.type.startsWith('image/')) return this.pickPdf(file);
    this.fileProblem = this.problem = '';
    this.files.pdf = null;
    this.converting = true;
    try {
      this.pickPdf(await pictureAsPdf(file));
    } catch {
      this.fileProblem = `${file.name} cannot be read as a picture. Save it as PNG or JPEG.`;
    }
    this.converting = false;
  }

  pickPdf(file: File | null | undefined): void {
    this.over = false;
    if (!file || !this.limits) return;
    this.fileProblem = this.problem = '';
    if (!/\.pdf$/i.test(file.name) && file.type !== 'application/pdf') {
      this.fileProblem = `${file.name} is no PDF file and no picture.`;
    } else if (file.size > this.limits.pdf_mb * 1024 * 1024) {
      this.fileProblem = `${file.name} has ${this.size(file)}. The limit is ${this.limits.pdf_mb} MB.`;
    }
    this.files.pdf = this.fileProblem ? null : file;
    if (this.files.pdf) this.nameBy(file);
  }

  async pickSound(file: File | null | undefined): Promise<void> {
    if (!file || this.converting) return;
    this.nameBy(file);
    if (!VIDEO.test(file.name) && !file.type.startsWith('video/')) {
      return this.keepSound(file, await lengthOf(file));
    }
    this.fileProblem = this.problem = '';
    this.files.recording = null;
    if (file.size > VIDEO_MB * 1024 * 1024) {
      this.fileProblem = `The video has ${this.size(file)}. The limit is ${VIDEO_MB} MB.`;
      return;
    }
    this.converting = true;
    try {
      const { sound, seconds } = await soundOf(file);
      await this.keepSound(sound, seconds);
    } catch {
      this.fileProblem = `No sound could be read from ${file.name}.`;
    }
    this.converting = false;
  }

  private async keepSound(file: File, seconds: number | null): Promise<void> {
    const { recording_minutes: minutes, recording_mb: mb } = this.limits!;
    this.fileProblem = this.problem = '';
    if (file.size > mb * 1024 * 1024) {
      this.fileProblem = `The sound has ${this.size(file)}. The limit is ${mb} MB.`;
    } else if (seconds !== null && seconds > minutes * 60 + 1) {
      this.fileProblem = `The sound takes ${clock(seconds)}. The limit is ${this.length}.`;
    }
    this.files.recording = this.fileProblem ? null : file;
    this.soundSeconds = seconds;
  }

  /** The recorder starts only after the people agreed. */
  async record(): Promise<void> {
    if (!this.agreed || this.asking || this.recorder?.on || !this.limits) return;
    this.fileProblem = '';
    this.asking = true;
    const recorder = new Recorder(this.limits.recording_minutes * 60, (sound) =>
      this.keepSound(sound, recorder.seconds),
    );
    this.recorder = recorder;
    try {
      await recorder.start();
    } catch {
      this.fileProblem =
        'The microphone could not be opened. Allow it for this site, or choose a sound file.';
    }
    this.asking = false;
  }

  drop(event: DragEvent): void {
    event.preventDefault();
    void this.pickPage(event.dataTransfer?.files[0]);
  }

  remove(): void {
    if (this.source === 'typed') return;
    this.files[this.source] = null;
    // The same file can be chosen again: the field would see no change.
    for (const field of [this.pdfField, this.soundField]) {
      if (field) field.nativeElement.value = '';
    }
  }

  save(): void {
    if (this.saving || !this.limits) return;
    this.problem = this.missing();
    if (this.problem) return;
    const about = this.fields?.read();
    if (!about) return;
    const form = new FormData();
    form.set('title', about.title);
    form.set('kind', about.kind);
    form.set('event_date', about.event_date);
    form.set('people', about.people);
    if (about.company_key) form.set('company_key', about.company_key);
    if (this.source === 'typed') form.set('text', this.text);
    else form.set('file', this.files[this.source]!);
    if (this.source === 'recording') form.set('agreed', 'true');
    this.saving = true;
    this.api.createNote(form).subscribe({
      next: (note) => {
        this.saved = true;
        void this.router.navigate(['/notes', note.note_id], { replaceUrl: true });
      },
      error: (error: HttpErrorResponse) => {
        this.saving = false;
        this.problem = messageOf(error);
      },
    });
  }

  private missing(): string {
    if (this.recorder?.on) return 'Stop the recording first.';
    if (this.converting) return 'The file is not ready yet.';
    if (this.source === 'typed') {
      if (!this.text.trim()) return 'Write the note first.';
      const max = this.limits!.typed_chars;
      return this.text.length > max
        ? `The text is over the limit of ${max.toLocaleString('en-US')} characters.`
        : '';
    }
    if (this.source === 'recording' && !this.agreed) {
      return 'Confirm first that the people agreed to be recorded.';
    }
    if (this.files[this.source]) return '';
    return this.source === 'pdf' ? 'Choose a PDF or a picture first.' : 'Record or choose a file first.';
  }

  /** The name of the file is a first title. */
  private nameBy(file: File): void {
    if (this.fields) this.fields.title ||= file.name.replace(/\.[^.]+$/, '').slice(0, 200);
  }

  /** Work that would be lost: a text, or a recording that runs or is not saved. */
  get unsaved(): boolean {
    return !this.saved && !!(this.text.trim() || this.recorder?.on || this.files.recording);
  }

  /** The router asks before it opens another screen. */
  mayLeave(): boolean {
    return !this.unsaved || confirm('Leave this page? The note is not saved.');
  }

  @HostListener('window:beforeunload', ['$event'])
  closing(event: BeforeUnloadEvent): void {
    if (this.unsaved) event.preventDefault();
  }
}
