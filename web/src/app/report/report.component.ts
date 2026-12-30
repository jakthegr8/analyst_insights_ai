import { Location } from '@angular/common';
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
import { Title } from '@angular/platform-browser';
import { ActivatedRoute, Router, UrlTree } from '@angular/router';
import { NgxUiLoaderService } from 'ngx-ui-loader';
import { Subscription } from 'rxjs';

import { ApiService } from '../core/api.service';
import { ApiError, KeyFact, ReportDetail, Source, Suggestion } from '../core/api.types';
import { ConversationListService } from '../core/conversation-list.service';
import { ReportFilesService } from '../core/report-files.service';
import { ViewService } from '../core/view.service';
import { AskEvent } from '../shared/answer/ask-box.component';
import { textToMark } from '../shared/answer/sources.component';
import { AskedPanelComponent } from '../shared/report-viewer/asked-panel.component';
import { ReportViewerComponent, StartedFile } from '../shared/report-viewer/report-viewer.component';
import { TurnPlace } from '../shared/report-viewer/turn-place';

/** The report screen: header, summary, questions on the report, key facts and the viewer. */
@Component({
  selector: 'aia-report',
  standalone: false,
  templateUrl: './report.component.html',
  styleUrls: ['../shared/report-viewer/screen.css', './report.component.css'],
})
export class ReportComponent implements OnInit, OnDestroy {
  private readonly api = inject(ApiService);
  private readonly files = inject(ReportFilesService);
  private readonly conversations = inject(ConversationListService);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly location = inject(Location);
  private readonly loader = inject(NgxUiLoaderService);
  private readonly view = inject(ViewService);
  private readonly tab = inject(Title);

  readonly factNames: Record<KeyFact['name'], string> = {
    rating: 'Rating',
    previous_rating: 'Previous rating',
    price_target: 'Price target',
    previous_price_target: 'Previous price target',
    price: 'Price',
    horizon: 'Horizon',
  };

  documentId = '';
  report: ReportDetail | null = null;
  problem: 'not_available' | 'failed' | null = null;
  starters: Suggestion[] = [];

  page = 1;
  highlight: string | null = null;
  /** The request for the file of this open of the report. The viewer takes it once. */
  startedFile: StartedFile | null = null;

  length: 'short' | 'long' = 'short';
  /** Hidden, the summary gives its room to the report. The choice stays for the next report. */
  summaryShown = true;
  /** The control that led to a page of the PDF, while the PDF stands under the text. */
  from: HTMLElement | null = null;
  fromAnswer = false;
  /** Where the user came from. */
  back: { text: string; link: UrlTree } = this.wayBack(undefined);
  readonly summaries = { short: new TurnPlace(), long: new TurnPlace() };
  /** The user's newest conversation on this report. */
  readonly asked = new TurnPlace(true);
  activeSource: number | null = null;

  @ViewChild(AskedPanelComponent) private panel?: AskedPanelComponent;

  /** A link to a cited page opens the report with the viewer in sight. */
  @ViewChild('viewer', { read: ElementRef })
  set viewerElement(element: ElementRef<HTMLElement> | undefined) {
    this.viewer = element;
    if (this.page > 1 || this.highlight) this.reveal();
  }
  private readonly host: ElementRef<HTMLElement> = inject(ElementRef);
  private pressed: HTMLElement | null = null;
  private viewer?: ElementRef<HTMLElement>;
  @ViewChild('viewer') private pdf?: ReportViewerComponent;

  private readonly routeChanges = new Subscription();
  private loading = Subscription.EMPTY;
  private startersLoading = Subscription.EMPTY;

  ngOnInit(): void {
    this.routeChanges.add(
      this.route.queryParamMap.subscribe((query) => {
        const state = this.location.getState() as { highlight?: unknown; back?: unknown } | null;
        this.back = this.wayBack(state?.back);
        const quote = state?.highlight;
        this.showPage(
          Math.max(1, Math.trunc(Number(query.get('page')))) || 1,
          typeof quote === 'string' ? quote : null,
        );
      }),
    );
    this.routeChanges.add(
      this.route.paramMap.subscribe((path) => {
        this.leave();
        this.documentId = path.get('document_id') ?? '';
        this.load();
      }),
    );
    this.routeChanges.add(
      this.conversations.deleted.subscribe((id) => {
        if (id === this.asked.conversationId) this.asked.clear();
      }),
    );
  }

  ngOnDestroy(): void {
    this.leave();
    this.routeChanges.unsubscribe();
    this.loading.unsubscribe();
    this.startersLoading.unsubscribe();
    this.dropFile();
    this.loader.stop('report');
  }

  load(): void {
    this.loading.unsubscribe();
    this.startersLoading.unsubscribe();
    this.dropFile();
    this.report = null;
    this.problem = null;
    this.starters = [];
    this.length = 'short';
    this.activeSource = null;
    this.from = null;
    for (const place of [this.summaries.short, this.summaries.long]) place.clear();

    // The tab has the word "Report" until the report is here, and when it cannot be shown.
    this.tab.setTitle('Report · Analyst Insights AI');
    this.loader.start('report');
    // The file is asked for now, and not when the viewer is on the page: that is after the reply
    // of `getReport`. Each open asks again: a report can be withdrawn or restricted in between.
    this.startedFile = new StartedFile(this.documentId, this.files.get(this.documentId));
    // The starter questions need the number of the report only, so they are asked for now too.
    this.loadStarters();
    this.loadAsked();
    this.loading = this.api.getReport(this.documentId).subscribe({
      next: (report) => {
        this.report = report;
        this.tab.setTitle(`${report.title} · Analyst Insights AI`);
        this.loader.stop('report');
      },
      error: (error: HttpErrorResponse) => {
        const code = (error.error as ApiError | null)?.error?.code;
        this.problem = code === 'restricted' || code === 'not_found' ? 'not_available' : 'failed';
        this.dropFile(); // no viewer is shown, and no panel
        this.asked.clear();
        this.loader.stop('report');
      },
    });
  }

  showLength(length: 'short' | 'long'): void {
    this.length = length;
    const place = this.summaries.long;
    if (length === 'long' && !place.busy && (!place.turn || place.turn.status === 'failed')) {
      this.summarise('long');
    }
  }

  toggleSummary(): void {
    this.summaryShown = !this.summaryShown;
    // The PDF library fits the page to its width again only when the window says "resize".
    setTimeout(() => window.dispatchEvent(new Event('resize')));
  }

  summarise(length: 'short' | 'long'): void {
    this.summaries[length].start({
      origin: 'report',
      action: length === 'long' ? 'summary_long' : 'summary_short',
      scope: { document_id: this.documentId },
      // No follow-up shows under a summary, so none is asked for: the turn ends sooner.
      suggestions: false,
    });
  }

  /** Shows the questions that the user asked on this report before, as the server gives them. */
  loadAsked(): void {
    this.asked.open(this.conversations.ofReport(this.documentId));
  }

  ask(event: AskEvent): void {
    this.activeSource = null;
    this.asked.start({
      origin: 'report',
      question: event.text,
      scope: { document_id: this.documentId },
      conversation_id: this.asked.conversationId,
      suggestion_id: event.suggestion_id ?? null,
    });
  }

  /** The ask screen of the view sends the question again with no scope, and shows the answer. */
  askAllReports(question: string | null): void {
    void this.router.navigate([this.view.askRoute], { state: { question } });
  }

  /** A citation leads to its page here. A source that is not this report is shown in the list. */
  openCitation(source: Source): void {
    if (this.isHere(source)) {
      this.openReport(source);
    } else {
      this.activeSource = source.no;
      this.panel?.focusActive();
    }
  }

  openReport(source: Source): void {
    this.activeSource = source.no;
    const highlight = textToMark(source);
    if (this.isHere(source)) {
      this.showPage(source.page_from ?? 1, highlight);
    } else if (source.document_id) {
      void this.router.navigate(['/reports', source.document_id], {
        queryParams: { page: source.page_from },
        state: { highlight },
      });
    }
  }

  /** The page of the address may lie after the end of the report. */
  inReport(report: ReportDetail, page: number): number {
    return Math.min(page, report.page_count);
  }

  showPage(page: number, highlight: string | null = null): void {
    this.page = page;
    // The same source again: the user may have scrolled away from its mark.
    if (highlight && highlight === this.highlight) this.pdf?.mark();
    this.highlight = highlight;
    this.reveal();
  }

  /** The viewer is below the fold on most screens: a page link must show its page. */
  private reveal(): void {
    this.from = this.leftBehind();
    this.fromAnswer = !!this.from?.closest('aia-turn, aia-sources');
    if (!this.from) return this.viewer?.nativeElement.scrollIntoView({ block: 'nearest' });
    // After the control that leads back is on the screen.
    setTimeout(() => {
      const beside = this.viewer?.nativeElement.parentElement;
      // Not `nearest`: that leaves the control out of view when the viewer is higher than the window.
      beside?.scrollIntoView({ block: 'start' });
      beside?.querySelector<HTMLElement>('.to-text')?.focus({ preventScroll: true });
    });
  }

  /** The pressed control, when the PDF stands under the text and not beside it. */
  private leftBehind(): HTMLElement | null {
    const text = this.host.nativeElement.querySelector<HTMLElement>('.reading');
    const viewer = this.viewer?.nativeElement;
    if (!text || !viewer) return null;
    const { right } = text.getBoundingClientRect();
    if (viewer.getBoundingClientRect().left >= right) return null;
    // Safari gives a pressed button no focus.
    const controls = [document.activeElement as HTMLElement | null, this.pressed];
    return controls.find((control) => control && text.contains(control)) ?? null;
  }

  @HostListener('pointerdown', ['$event'])
  press(event: PointerEvent): void {
    this.pressed = (event.target as HTMLElement).closest('button, a');
  }

  /** Escape does the same, but not in the full window of the viewer: there it closes that window. */
  @HostListener('document:keydown.escape', ['$event'])
  goBack(event?: Event): void {
    const { from } = this;
    if (!from || event?.defaultPrevented || this.pdf?.full) return;
    this.from = null;
    // The next press on the same number opens its page again.
    this.activeSource = null;
    from.scrollIntoView({ block: 'center' });
    from.focus({ preventScroll: true });
  }

  /** `back`: the address that a screen of the application hands over with its link. */
  private wayBack(back: unknown): { text: string; link: UrlTree } {
    const names: [string, string][] = [
      ['/coverage', 'Back to coverage'],
      ['/results', 'Back to results'],
      ['/chat', 'Back to the conversation'],
    ];
    const known = typeof back === 'string' && names.find(([start]) => back.startsWith(start));
    return known
      ? { text: known[1], link: this.router.parseUrl(back) }
      : { text: 'Back to reports', link: this.router.parseUrl('/reports') };
  }

  /** The file of one report never reaches the viewer of another, or a screen that is closed. */
  private dropFile(): void {
    this.startedFile?.cancel();
    this.startedFile = null;
  }

  private leave(): void {
    const { conversationId } = this.asked;
    if (conversationId) this.conversations.leaveReport(this.documentId, conversationId);
  }

  private isHere(source: Source): boolean {
    return source.document_id === this.documentId;
  }

  private loadStarters(): void {
    this.startersLoading = this.api
      .listStarters({ screen: 'report', document_id: this.documentId })
      .subscribe({
        next: (list) => (this.starters = list.items),
        error: () => (this.starters = []), // the ask box works without them
      });
  }
}
