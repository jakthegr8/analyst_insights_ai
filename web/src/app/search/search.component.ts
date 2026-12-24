import { Component, inject, OnDestroy, OnInit } from '@angular/core';
import { NgxUiLoaderService } from 'ngx-ui-loader';
import { forkJoin, of, Subject, Subscription } from 'rxjs';

import { ApiService } from '../core/api.service';
import {
  Block,
  CompanyOption,
  ReportFacets,
  ReportList,
  ReportsQuery,
  ResearchArea,
} from '../core/api.types';
import { keep, kept } from '../core/kept';
import { Pages } from '../core/pager.component';
import { SessionService } from '../core/session.service';
import { companyName, companyOptions } from '../shared/report-viewer/company-options';
import { TurnPlace } from '../shared/report-viewer/turn-place';

type Filters = Omit<ReportsQuery, 'company' | 'page' | 'page_size'>;
type Applied = Omit<ReportsQuery, 'page' | 'page_size'>;

/** The number of topics that the browser keeps for a user. */
const RECENT = 8;

/** The report search: by attributes from the catalogue, by topic with a turn. */
@Component({
  selector: 'aia-search',
  standalone: false,
  templateUrl: './search.component.html',
  styleUrls: ['../shared/report-viewer/screen.css', './search.component.css'],
})
export class SearchComponent implements OnInit, OnDestroy {
  private readonly api = inject(ApiService);
  private readonly loader = inject(NgxUiLoaderService);
  // A browser that two people use keeps a list for each of them.
  private readonly recentKey = `recent-topics.${inject(SessionService).state?.user.user_key ?? ''}`;

  readonly areaNames: Record<ResearchArea, string> = {
    equity: 'Equity',
    economics: 'Economics',
    ficc: 'FICC',
  };

  /** What the filter fields hold. */
  filters: Filters = {};
  company: CompanyOption | null = null;
  facets: ReportFacets | null = null;
  list: ReportList | null = null;
  busy = false;
  failed = false;

  readonly typed = new Subject<string>();
  readonly companyName = companyName;
  readonly companies$ = companyOptions(this.api, this.typed);

  topic = '';
  readonly found = new TurnPlace();
  /** The topics that this user searched in this browser, the newest first. */
  recent: string[] = this.readRecent();

  /** The filters of the list that is shown: the page buttons keep to them. */
  private applied: Applied = {};
  private page = 1;
  private loading = Subscription.EMPTY;

  ngOnInit(): void {
    this.load();
  }

  ngOnDestroy(): void {
    this.loading.unsubscribe();
    this.loader.stop('search');
  }

  get pages(): number {
    return this.list ? Math.max(1, Math.ceil(this.list.total / this.list.page_size)) : 1;
  }

  /** The reports that the topic search found, each with its snippet. */
  /** The topic results show 10 a page. */
  readonly hitPages = new Pages(10);

  get hits(): NonNullable<Block['report_hit']>[] {
    return (this.found.turn?.blocks ?? []).flatMap((block) => block.report_hit ?? []);
  }

  get notices(): Block[] {
    return (this.found.turn?.blocks ?? []).filter((block) => block.kind === 'notice');
  }

  /** The recent topics that hold the typed text. The topic of the field itself is not offered. */
  get matchingRecent(): string[] {
    const typed = this.topic.trim().toLowerCase();
    return this.recent.filter((past) => {
      const text = past.toLowerCase();
      return text.includes(typed) && text !== typed;
    });
  }

  clearRecent(): void {
    this.recent = [];
    keep(this.recentKey, '[]');
  }

  search(companyField: HTMLInputElement): void {
    // A text with no company chosen is no filter, so the field does not keep it.
    if (!this.company) companyField.value = '';
    // A field that is empty or cleared is no filter.
    this.applied = Object.fromEntries(
      Object.entries({ ...this.filters, company: this.company?.company_key }).filter(
        ([, value]) => value,
      ),
    ) as Applied;
    this.show(1);
  }

  show(page: number): void {
    this.page = page;
    this.load();
  }

  load(): void {
    this.loading.unsubscribe();
    this.busy = true;
    this.failed = false;
    if (!this.facets) this.loader.start('search');
    this.loading = forkJoin({
      facets: this.facets ? of(this.facets) : this.api.getReportFacets(),
      list: this.api.listReports({ ...this.applied, page: this.page, page_size: 20 }),
    }).subscribe({
      next: ({ facets, list }) => {
        this.facets = facets;
        this.list = list;
        this.finish();
      },
      error: () => {
        this.failed = true;
        this.finish();
      },
    });
  }

  searchTopic(): void {
    const question = this.topic.trim();
    if (!question || this.found.busy) return;
    const others = this.recent.filter((past) => past.toLowerCase() !== question.toLowerCase());
    this.recent = [question, ...others].slice(0, RECENT);
    keep(this.recentKey, JSON.stringify(this.recent));
    this.hitPages.go(1);
    this.found.start({ origin: 'search', action: 'topic_search', question });
  }

  private readRecent(): string[] {
    try {
      const list: unknown = JSON.parse(kept(this.recentKey) ?? '[]');
      return Array.isArray(list) ? list.filter((item) => typeof item === 'string') : [];
    } catch {
      return [];
    }
  }

  private finish(): void {
    this.busy = false;
    this.loader.stop('search');
  }
}
