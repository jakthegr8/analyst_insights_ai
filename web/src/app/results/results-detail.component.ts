import { HttpErrorResponse } from '@angular/common/http';
import { Component, inject, OnDestroy, OnInit } from '@angular/core';
import { ActivatedRoute, Router } from '@angular/router';
import { NgxUiLoaderService } from 'ngx-ui-loader';
import { Subscription } from 'rxjs';

import { ApiService } from '../core/api.service';
import {
  ApiError,
  ResultsChange,
  ResultsDetail,
  ResultsHistory,
  ResultsSource,
  Source,
} from '../core/api.types';
import { ConversationListService } from '../core/conversation-list.service';
import { ViewService } from '../core/view.service';
import { AskEvent } from '../shared/answer/ask-box.component';
import { textToMark } from '../shared/answer/sources.component';
import { TurnPlace } from '../shared/report-viewer/turn-place';

/** The size of a chart, in the units of its view box. */
const WIDTH = 200;
const HEIGHT = 80;

interface Chart {
  history: ResultsHistory;
  dots: { x: number; y: number }[];
  line: string;
}

/** The results that one report or company release states (docs/specs/17-results.md). */
@Component({
  selector: 'aia-results-detail',
  standalone: false,
  templateUrl: './results-detail.component.html',
  styleUrls: [
    '../shared/report-viewer/screen.css',
    '../shared/answer/citation.css',
    './results.css',
  ],
})
export class ResultsDetailComponent implements OnInit, OnDestroy {
  private readonly api = inject(ApiService);
  private readonly conversations = inject(ConversationListService);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly loader = inject(NgxUiLoaderService);
  private readonly view = inject(ViewService);

  readonly kinds = {
    event: 'Event',
    management: 'Management view',
    risk: 'Risk, linked to this quarter',
  };
  readonly changes: Record<NonNullable<ResultsChange['change']>, string> = {
    raised: 'Raised',
    lowered: 'Lowered',
    held: 'No change',
    changed: 'Changed',
    new: 'New',
  };

  documentId = '';
  results: ResultsDetail | null = null;
  problem: 'not_available' | 'failed' | null = null;
  source: ResultsSource | null = null;
  charts: Chart[] = [];
  /** The quarter that the user points at: every chart shows it. */
  quarter = '';

  readonly asked = new TurnPlace(true);
  activeSource: number | null = null;

  private readonly address = new Subscription();
  private loading = Subscription.EMPTY;

  ngOnInit(): void {
    this.address.add(
      this.route.paramMap.subscribe((path) => {
        this.leave();
        this.documentId = path.get('document_id') ?? '';
        this.load();
      }),
    );
  }

  ngOnDestroy(): void {
    this.leave();
    this.address.unsubscribe();
    this.loading.unsubscribe();
    this.loader.stop('results');
  }

  load(): void {
    this.loading.unsubscribe();
    this.results = this.source = this.problem = this.activeSource = null;
    this.loader.start('results');
    this.loadAsked();
    this.loading = this.api.getResults(this.documentId).subscribe({
      next: (results) => {
        this.results = results;
        this.source = results.sources[0] ?? null;
        this.quarter = results.quarter_label;
        this.charts = results.history.map(chart);
        this.loader.stop('results');
      },
      error: (error: HttpErrorResponse) => {
        const code = (error.error as ApiError | null)?.error?.code;
        this.problem = code === 'restricted' || code === 'not_found' ? 'not_available' : 'failed';
        this.asked.clear();
        this.loader.stop('results');
      },
    });
  }

  choose(no: number): void {
    this.source = this.results?.sources.find((one) => one.no === no) ?? null;
  }

  openQuarter(documentId: string): void {
    void this.router.navigate(['/results', documentId]);
  }

  get kind(): 'release' | 'report' {
    return this.results?.url ? 'release' : 'report';
  }

  get figuresTitle(): string {
    return this.results?.url ? 'Figures of the quarter' : 'Actual against estimate';
  }

  hasEstimate(results: ResultsDetail): boolean {
    return results.figures.some(({ estimate }) => estimate);
  }

  valueAt(one: Chart): string {
    return one.history.points.find(({ quarter }) => quarter === this.quarter)?.text ?? 'Not stated';
  }

  /** The same conversation as on the report screen: both are on this report. */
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

  askAllReports(question: string | null): void {
    void this.router.navigate([this.view.askRoute], { state: { question } });
  }

  openReport(source: Source): void {
    if (!source.document_id) return;
    void this.router.navigate(['/reports', source.document_id], {
      queryParams: { page: source.page_from },
      state: { highlight: textToMark(source) },
    });
  }

  private leave(): void {
    const { conversationId } = this.asked;
    if (conversationId) this.conversations.leaveReport(this.documentId, conversationId);
  }
}

/** Each chart has a scale of its own, from its lowest value to its highest. */
function chart(history: ResultsHistory): Chart {
  const values = history.points.map(({ value }) => value);
  const low = Math.min(...values);
  const range = Math.max(...values) - low;
  const dots = values.map((value, at) => ({
    x: (WIDTH / values.length) * (at + 0.5),
    y: range ? HEIGHT - 10 - ((value - low) / range) * (HEIGHT - 20) : HEIGHT / 2,
  }));
  return { history, dots, line: dots.map(({ x, y }) => `${x},${y}`).join(' ') };
}
