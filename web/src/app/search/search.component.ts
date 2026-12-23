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
import { companyName, companyOptions } from '../shared/report-viewer/company-options';
import { TurnPlace } from '../shared/report-viewer/turn-place';

type Filters = Omit<ReportsQuery, 'company' | 'page' | 'page_size'>;
type Applied = Omit<ReportsQuery, 'page' | 'page_size'>;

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
  get hits(): NonNullable<Block['report_hit']>[] {
    return (this.found.turn?.blocks ?? []).flatMap((block) => block.report_hit ?? []);
  }

  get notices(): Block[] {
    return (this.found.turn?.blocks ?? []).filter((block) => block.kind === 'notice');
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
    if (question) this.found.start({ origin: 'search', action: 'topic_search', question });
  }

  private finish(): void {
    this.busy = false;
    this.loader.stop('search');
  }
}
