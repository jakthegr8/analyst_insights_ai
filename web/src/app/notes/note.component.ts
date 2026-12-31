import { HttpErrorResponse } from '@angular/common/http';
import { Component, ElementRef, inject, OnDestroy, OnInit, ViewChild } from '@angular/core';
import { ActivatedRoute, Router } from '@angular/router';
import { NgxUiLoaderService } from 'ngx-ui-loader';
import { combineLatest, Subscription, timer } from 'rxjs';

import { ApiService } from '../core/api.service';
import { NoteChange, NoteDetail } from '../core/api.types';
import { ICONS } from '../core/chat-frame/icons';
import { SessionService } from '../core/session.service';
import { NoteFieldsComponent } from './note-fields.component';
import {
  clock,
  codeOf,
  companyText,
  failedText,
  kindText,
  messageOf,
  paragraphs,
  sourceText,
} from './note-words';
import { SoundComponent } from './sound.component';

const AGAIN_MS = 2000;

/** One note: its text with numbered paragraphs, its PDF, or its sound with what was said. */
@Component({
  selector: 'aia-note',
  standalone: false,
  templateUrl: './note.component.html',
  styleUrls: ['../shared/report-viewer/screen.css', './notes.css', './note.component.css'],
})
export class NoteComponent implements OnInit, OnDestroy {
  private readonly api = inject(ApiService);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly loader = inject(NgxUiLoaderService);
  private readonly host: ElementRef<HTMLElement> = inject(ElementRef);
  readonly session = inject(SessionService);

  readonly icons = ICONS;
  readonly clock = clock;
  readonly companyText = companyText;
  readonly sourceText = sourceText;
  readonly kindText = kindText;
  readonly failedText = failedText;
  readonly readFile = (id: string) => this.api.getNoteFile(id);
  readonly delete = () => this.api.deleteNote(this.noteId);

  noteId = '';
  note: NoteDetail | null = null;
  lines: string[] = [];
  /** Why the note is not here: the words of the server. */
  problem = '';
  gone = false;
  /** The way back to the screen that led here. */
  back = { text: 'My notes', link: '/notes' };

  /** The place of the address: a page, a paragraph, or a second of the sound. */
  page = 1;
  paragraph: number | null = null;
  second: number | null = null;
  highlight: string | null = null;

  editing = false;
  text = '';
  /** The texts of a recording while the user corrects them, one for each part. */
  partTexts: string[] = [];
  names: string[] = [];
  saving = false;
  saveProblem = '';
  /** Another window changed the note: the user can take the new one. */
  stale = false;
  namesProblem = '';
  /** What was saved last. */
  said = '';

  @ViewChild(NoteFieldsComponent) private fields?: NoteFieldsComponent;
  @ViewChild(SoundComponent) sound?: SoundComponent;

  private readonly address = new Subscription();
  private loading = Subscription.EMPTY;

  ngOnInit(): void {
    this.address.add(
      combineLatest([this.route.paramMap, this.route.queryParamMap]).subscribe(([path, query]) => {
        const whole = (name: string) => {
          const value = Math.trunc(Number(query.get(name)));
          return query.has(name) && value >= 0 ? value : null;
        };
        this.page = whole('page') || 1;
        this.paragraph = whole('p');
        this.second = whole('t');
        const { highlight, back } = history.state ?? {};
        this.highlight = typeof highlight === 'string' ? highlight : null;
        this.back = wayBack(back);
        const id = path.get('note_id') ?? '';
        if (id !== this.noteId) {
          this.noteId = id;
          this.note = null;
          this.editing = false;
          this.load();
        } else {
          this.reveal();
        }
      }),
    );
  }

  ngOnDestroy(): void {
    this.address.unsubscribe();
    this.loading.unsubscribe();
    this.loader.stop('note');
  }

  load(): void {
    this.loading.unsubscribe();
    this.problem = '';
    this.gone = false;
    if (!this.note) this.loader.start('note');
    this.loading = this.api.getNote(this.noteId).subscribe({
      next: (note) => {
        const first = !this.note;
        this.loader.stop('note');
        this.show(note);
        // A later look at the note leaves the user where they are.
        if (first) this.reveal();
      },
      error: (error: HttpErrorResponse) => {
        this.loader.stop('note');
        // A note that is on the page stays: the next look may work.
        if (this.note) return this.follow();
        this.gone = error.status === 404;
        this.problem = messageOf(error);
      },
    });
  }

  /** The part that is played now, or that the address names. */
  get part(): number {
    const time = this.sound?.time ?? this.second ?? 0;
    // The address holds whole seconds and a part may start in the middle of one.
    return (this.note?.parts ?? []).filter(({ start }) => Math.floor(start) <= time).length - 1;
  }

  speakerName(no: number): string {
    return this.note?.speakers[no - 1] || `Speaker ${no}`;
  }

  get speakerNumbers(): number[] {
    return [...new Set(this.note?.parts?.map(({ speaker }) => speaker))].sort((a, b) => a - b);
  }

  edit(): void {
    const note = this.note!;
    this.text = note.text ?? '';
    this.partTexts = note.parts?.map(({ text }) => text) ?? [];
    this.saveProblem = this.said = '';
    this.stale = false;
    this.editing = true;
  }

  cancel(): void {
    this.editing = false;
  }

  save(): void {
    const about = this.fields?.read();
    if (this.saving || !about) return;
    const { source, parts } = this.note!;
    if (source === 'typed' && !this.text.trim()) {
      this.saveProblem = 'The note needs a text. Delete the note if you do not want it.';
      return;
    }
    this.send(
      {
        version: this.note!.version,
        ...about,
        ...(source === 'typed' && { text: this.text }),
        ...(parts && { part_texts: this.partTexts }),
      },
      () => {
        this.editing = false;
        this.said = 'The note is saved.';
      },
      (message) => (this.saveProblem = message),
    );
  }

  saveNames(): void {
    if (this.saving) return;
    const { version, title, kind, event_date, company, people } = this.note!;
    this.namesProblem = '';
    this.send(
      {
        version,
        title,
        kind,
        event_date,
        company_key: company?.company_key ?? null,
        people,
        speakers: this.names.map((name) => name.trim()),
      },
      () => (this.said = 'The names are saved.'),
      (message) => (this.namesProblem = message),
    );
  }

  /** The user leaves their own text and takes the note as it is now. */
  takeNewer(): void {
    this.editing = this.stale = false;
    this.namesProblem = '';
    this.load();
  }

  toList(): void {
    void this.router.navigateByUrl('/notes?tab=deleted');
  }

  private send(change: NoteChange, saved: () => void, failed: (message: string) => void): void {
    this.saving = true;
    this.saveProblem = this.said = '';
    this.stale = false;
    this.loading.unsubscribe();
    this.api.updateNote(this.noteId, change).subscribe({
      next: (note) => {
        this.saving = false;
        this.show(note);
        saved();
      },
      error: (error: HttpErrorResponse) => {
        this.saving = false;
        this.stale = codeOf(error) === 'changed_meanwhile';
        failed(messageOf(error));
      },
    });
  }

  private show(note: NoteDetail): void {
    const first = this.note?.note_id !== note.note_id || this.note.version !== note.version;
    this.note = note;
    this.lines = paragraphs(note);
    // A look at a note that is still being read leaves what the user types.
    if (first || this.names.length !== this.speakerNumbers.length) {
      const last = Math.max(0, ...this.speakerNumbers, note.speakers.length);
      this.names = Array.from({ length: last }, (_, at) => note.speakers[at] ?? '');
    }
    this.follow();
  }

  /** While the application reads the note, the page looks again. */
  private follow(): void {
    if (this.note?.status !== 'reading') return;
    this.loading = timer(AGAIN_MS).subscribe(() => this.load());
  }

  /** Shows the place that a source names. */
  private reveal(): void {
    if (!this.paragraph && this.second === null) return;
    setTimeout(() => {
      const place = this.host.nativeElement.querySelector<HTMLElement>('.marked');
      place?.scrollIntoView({ block: 'center' });
      place?.focus({ preventScroll: true });
    });
  }
}

/** The names of the screens that lead to a note. */
export function wayBack(back: unknown): { text: string; link: string } {
  const names: [string, string][] = [
    ['/chat', 'Back to the conversation'],
    ['/notes/models', 'Back to the NAV model'],
    ['/notes/drafts', 'Back to the draft'],
  ];
  const known = typeof back === 'string' && names.find(([start]) => back.startsWith(start));
  return known ? { text: known[1], link: back } : { text: 'My notes', link: '/notes' };
}
