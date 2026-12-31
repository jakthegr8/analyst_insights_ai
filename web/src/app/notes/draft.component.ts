import { HttpErrorResponse } from '@angular/common/http';
import { Component, ElementRef, inject, OnDestroy, OnInit } from '@angular/core';
import { ActivatedRoute, Router } from '@angular/router';
import { NgxUiLoaderService } from 'ngx-ui-loader';
import { Subscription, timer } from 'rxjs';

import { ApiService } from '../core/api.service';
import { DraftDetail, DraftSection } from '../core/api.types';
import { ICONS } from '../core/chat-frame/icons';
import { SessionService } from '../core/session.service';
import { placeParams } from '../shared/answer/sources.component';
import { inputText } from './model-values';
import { counted, fileMessageOf, listed, messageOf, placesText, save } from './note-words';

const AGAIN_MS = 2000;
const HEADINGS: Record<DraftSection['key'], string> = {
  summary: 'Summary',
  rating_and_target: 'Rating and price target',
  company: 'Company',
  industry: 'Industry',
  management: 'Management',
  mine: 'The mine and its operations',
  financial_position: 'Financial position',
  valuation: 'Valuation',
  risks: 'Risks',
  missing: 'What is missing',
  sources: 'Sources',
};

/** The draft of an initiation report, as the Word file holds it. */
@Component({
  selector: 'aia-draft',
  standalone: false,
  templateUrl: './draft.component.html',
  styleUrls: ['../shared/report-viewer/screen.css', './notes.css', './draft.component.css'],
})
export class DraftComponent implements OnInit, OnDestroy {
  private readonly api = inject(ApiService);
  private readonly route = inject(ActivatedRoute);
  readonly router = inject(Router);
  private readonly loader = inject(NgxUiLoaderService);
  private readonly host: ElementRef<HTMLElement> = inject(ElementRef);
  readonly session = inject(SessionService);

  readonly icons = ICONS;
  readonly counted = counted;
  readonly headings = HEADINGS;
  readonly placesText = placesText;
  readonly placeParams = placeParams;
  readonly delete = () => this.api.deleteDraft(this.draftId);

  draftId = '';
  detail: DraftDetail | null = null;
  problem = '';
  gone = false;
  /** What the sections and the inputs lack, as sentences. */
  missing: string[] = [];
  noSource: string[] = [];
  fetching = false;
  fetchProblem = '';

  private readonly address = new Subscription();
  private loading = Subscription.EMPTY;

  ngOnInit(): void {
    this.address.add(
      this.route.paramMap.subscribe((path) => {
        this.draftId = path.get('draft_id') ?? '';
        this.detail = null;
        this.load();
      }),
    );
  }

  ngOnDestroy(): void {
    this.address.unsubscribe();
    this.loading.unsubscribe();
    this.loader.stop('draft');
  }

  load(): void {
    this.loading.unsubscribe();
    this.problem = '';
    if (!this.detail) this.loader.start('draft');
    this.loading = this.api.getDraft(this.draftId).subscribe({
      next: (detail) => {
        this.loader.stop('draft');
        this.detail = detail;
        this.read(detail);
        this.follow();
      },
      error: (error: HttpErrorResponse) => {
        this.loader.stop('draft');
        // The next look may work.
        if (this.detail && error.status !== 404) return this.follow();
        this.detail = null;
        this.gone = error.status === 404 || error.status === 403;
        this.problem = messageOf(error);
      },
    });
  }

  /** What the list of sections says of each. */
  stateOf(section: DraftSection): string {
    const { sources } = this.detail!.draft;
    if (section.key === 'valuation') return 'From the model';
    if (section.key === 'missing') return counted(this.missing.length, 'point');
    if (section.key === 'sources') return counted(sources.length, 'note');
    if (section.state === 'blank') return 'For you to fill';
    if (section.state === 'no_source') return 'No source';
    return counted(section.sentences.length, 'sentence');
  }

  /** Where a sentence comes from: the note at its first place. */
  linkOf(no: number): { note: string; query: Record<string, number>; title: string } | null {
    const source = this.detail!.draft.sources.find((one) => one.no === no);
    if (!source) return null;
    return { note: source.note_id, query: placeParams(source.places[0]), title: source.title };
  }

  /** The hash route takes the address, so a link to a section moves by code. */
  show(key: string): void {
    const heading = this.host.nativeElement.querySelector<HTMLElement>(`#section-${key}`);
    heading?.scrollIntoView({ block: 'start' });
    heading?.focus({ preventScroll: true });
  }

  download(): void {
    if (this.fetching) return;
    this.fetching = true;
    this.fetchProblem = '';
    this.api.getDraftFile(this.draftId).subscribe({
      next: (file) => {
        this.fetching = false;
        save(file, `Draft ${this.detail!.draft.model.company.name}, initiation.docx`);
      },
      error: async (error: HttpErrorResponse) => {
        this.fetching = false;
        this.fetchProblem = await fileMessageOf(error);
      },
    });
  }

  toList(): void {
    void this.router.navigateByUrl('/notes?tab=drafts');
  }

  private read({ draft: { sections, model } }: DraftDetail): void {
    this.noSource = sections
      .filter(({ state }) => state === 'no_source')
      .map(({ key }) => HEADINGS[key]);
    const typed = model.inputs
      .filter(({ state }) => state === 'typed')
      .map(({ name }) => inputText(model, name).label);
    const has = (count: number) => (count === 1 ? 'has' : 'have');
    this.missing = [
      this.noSource.length &&
        `${sentence(listed(this.noSource))} ${has(this.noSource.length)} no source in your notes.`,
      typed.length &&
        `${sentence(listed(typed))} ${has(typed.length)} no source: you typed the value.`,
      'The rating and the price target are yours to set.',
    ].filter((text) => typeof text === 'string');
  }

  /** While the application writes the draft, the page looks again. */
  private follow(): void {
    if (this.detail?.draft.status !== 'writing') return;
    this.loading = timer(AGAIN_MS).subscribe(() => this.load());
  }
}

/** "Industry, Management and Risks": one capital, at the start. */
function sentence(text: string): string {
  return text.charAt(0) + text.slice(1).toLowerCase();
}
