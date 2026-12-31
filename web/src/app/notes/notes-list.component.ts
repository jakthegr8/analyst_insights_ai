import { HttpErrorResponse } from '@angular/common/http';
import { Component, inject, OnDestroy, OnInit } from '@angular/core';
import { ActivatedRoute, Router } from '@angular/router';
import { NgxUiLoaderService } from 'ngx-ui-loader';
import { debounceTime, forkJoin, Subject, Subscription, timer } from 'rxjs';

import { ApiService } from '../core/api.service';
import { DraftSummary, ModelSummary, NoteItem, NoteList, NoteSummary } from '../core/api.types';
import { ICONS } from '../core/chat-frame/icons';
import { Pages } from '../core/pager.component';
import { SessionService } from '../core/session.service';
import { CURRENCIES, shown } from './model-values';
import { companyText, counted, failedText, KINDS, kindText, messageOf, sourceText } from './note-words';

const AGAIN_MS = 2000;

/** The notes of the user, their NAV models and drafts (docs/specs/19-notes-and-drafts.md). */
@Component({
  selector: 'aia-notes-list',
  standalone: false,
  templateUrl: './notes-list.component.html',
  styleUrls: ['../shared/report-viewer/screen.css', './notes.css', './notes-list.component.css'],
})
export class NotesListComponent implements OnInit, OnDestroy {
  private readonly api = inject(ApiService);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly loader = inject(NgxUiLoaderService);
  readonly session = inject(SessionService);

  readonly icons = ICONS;
  readonly kinds = KINDS;
  readonly sourceText = sourceText;
  readonly companyText = companyText;
  readonly failedText = failedText;
  readonly counted = counted;
  readonly kindText = kindText;
  readonly pages = new Pages(10);
  readonly modelPages = new Pages(4);
  readonly draftPages = new Pages(4);

  list: NoteList | null = null;
  models: ModelSummary[] = [];
  drafts: DraftSummary[] = [];
  failed = false;
  /** Another list of words is on its way. */
  busy = false;

  /** Of the address, so that "back" from a note gives the same list. */
  deletedOnly = false;
  /** The open list of the page. `null`: the notes. */
  tab: 'models' | 'drafts' | null = null;
  readonly tabs = [
    { tab: null, text: 'Notes', count: () => this.list?.total ?? 0 },
    { tab: 'models', text: 'NAV models', count: () => this.models.length },
    { tab: 'drafts', text: 'Report drafts', count: () => this.drafts.length },
  ];
  words = '';
  company: string | null = null;
  kind: NoteSummary['kind'] | null = null;

  /** What the user asks of the notes. */
  question = '';

  rows: NoteItem[] = [];
  /** Each company of a note that was listed, by its key. */
  readonly companies = new Map<string, string>();

  /** The deleted note that comes back now. */
  restoring: string | null = null;
  /** What became of a restored note. */
  said = '';
  problem: { id: string; text: string } | null = null;

  readonly typed = new Subject<void>();
  private readonly address = new Subscription();
  private loading = Subscription.EMPTY;
  /** The words that were asked of the server last. `null`: nothing was asked. */
  private asked: string | null = null;

  ngOnInit(): void {
    this.address.add(this.typed.pipe(debounceTime(300)).subscribe(() => this.choose()));
    this.address.add(
      this.route.queryParamMap.subscribe((query) => {
        // An account that only reads has deleted nothing.
        this.deletedOnly = query.get('tab') === 'deleted' && this.session.notes === 'own';
        const tab = query.get('tab');
        this.tab = tab === 'models' || tab === 'drafts' ? tab : null;
        this.words = query.get('words') ?? '';
        this.company = query.get('company');
        this.kind = KINDS.find(({ value }) => value === query.get('kind'))?.value ?? null;
        if (this.asked !== this.words) this.load();
        else this.show();
      }),
    );
  }

  ngOnDestroy(): void {
    this.address.unsubscribe();
    this.loading.unsubscribe();
    this.loader.stop('notes');
  }

  /** `quiet`: the page reads the lists again by itself, and a failure of it changes nothing. */
  load(quiet = false): void {
    this.loading.unsubscribe();
    this.asked = this.words;
    if (!quiet) this.failed = false;
    this.busy = !quiet;
    if (!this.list) this.loader.start('notes');
    this.loading = forkJoin([
      this.api.listNotes(this.words.trim()),
      this.api.listModels(),
      this.api.listDrafts(),
    ]).subscribe({
      next: ([list, models, drafts]) => {
        this.list = list;
        this.models = models.items;
        this.drafts = drafts.items;
        for (const { company } of list.items) {
          if (company) this.companies.set(company.company_key, companyText(company));
        }
        this.show();
        this.finish();
        this.follow();
      },
      error: () => {
        this.failed = !quiet;
        this.finish();
        if (quiet) this.follow();
      },
    });
  }

  /** A choice goes into the address, and the address shows the list. */
  choose(): void {
    this.pages.go(1);
    void this.router.navigate([], {
      relativeTo: this.route,
      queryParams: {
        words: this.words || null,
        company: this.company,
        kind: this.kind,
      },
      replaceUrl: true,
    });
  }

  /** The chat asks the question of the notes. */
  ask(): void {
    const question = this.question.trim();
    if (!question) return;
    void this.router.navigate(['/chat'], { state: { question, answerFrom: 'notes' } });
  }

  clear(): void {
    this.words = '';
    this.company = this.kind = null;
    this.choose();
  }

  /** A few notes are all in view: the lists that filter them come with more. */
  get many(): boolean {
    return (this.list?.total ?? 0) > 5;
  }

  get filtered(): boolean {
    return !!(this.words.trim() || this.company || this.kind);
  }

  /** The account may save and holds nothing yet: the page says how to start. */
  get first(): boolean {
    const { total, deleted } = this.list!;
    const held = total + deleted.length + this.models.length + this.drafts.length;
    return this.session.notes === 'own' && !held;
  }

  navText({ currency, nav_per_share }: ModelSummary): string {
    const money = CURRENCIES[currency as keyof typeof CURRENCIES] ?? currency;
    return `${money} ${shown(nav_per_share, 2)}`;
  }

  restore(note: NoteSummary): void {
    if (this.restoring) return;
    this.restoring = note.note_id;
    this.said = '';
    this.problem = null;
    this.api.restoreNote(note.note_id).subscribe({
      next: () => {
        this.restoring = null;
        this.said = `“${note.title}” is back in your notes.`;
        this.load(true);
      },
      error: (error: HttpErrorResponse) => {
        this.restoring = null;
        this.problem = { id: note.note_id, text: messageOf(error) };
      },
    });
  }

  private show(): void {
    this.rows = (this.list?.items ?? []).filter(
      ({ company, kind }) =>
        (!this.company || company?.company_key === this.company) &&
        (!this.kind || kind === this.kind),
    );
  }

  /** While the application reads a note or writes a draft, the page looks again. */
  private follow(): void {
    const works =
      this.list?.items.some(({ status }) => status === 'reading') ||
      this.drafts.some(({ status }) => status === 'writing');
    if (works) this.loading = timer(AGAIN_MS).subscribe(() => this.load(true));
  }

  private finish(): void {
    this.busy = false;
    this.loader.stop('notes');
  }
}
