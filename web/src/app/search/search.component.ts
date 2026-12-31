import { Component, ElementRef, inject, OnDestroy, OnInit, ViewChild } from '@angular/core';
import { MatAutocompleteTrigger } from '@angular/material/autocomplete';
import { NavigationEnd, Router } from '@angular/router';
import { NgxUiLoaderService } from 'ngx-ui-loader';
import { filter, forkJoin, of, Subject, Subscription } from 'rxjs';

import { ApiService } from '../core/api.service';
import { Block, CompanyOption, ReportFacets, ReportList, ResearchArea } from '../core/api.types';
import { keep, kept } from '../core/kept';
import { Pages } from '../core/pager.component';
import { SessionService } from '../core/session.service';
import { UtcPipe } from '../shared/answer/utc.pipe';
import { companyName, companyOptions } from '../shared/report-viewer/company-options';
import { TurnPlace } from '../shared/report-viewer/turn-place';
import { Applied, Filters, SearchPlaceService } from './search-place.service';

/** The number of topics that the browser keeps for a user. */
const RECENT = 8;

const CHOOSE_COMPANY = 'Choose a company from the list.';

/** What the text of an empty list calls each filter. */
const FILTER_NAMES: Record<keyof Applied, string> = {
  company: 'company',
  name: 'title or file name',
  doc_kind: 'report type',
  report_reason: 'report reason',
  research_area: 'research area',
  sector: 'sector',
  industry: 'industry',
  subject: 'subject',
  frequency: 'frequency',
  series: 'series',
  region: 'region',
  analyst: 'analyst',
  published_from: 'published from',
  published_to: 'published to',
};

/** The number of the last page of a list. */
const lastPage = (list: ReportList) => Math.max(1, Math.ceil(list.total / list.page_size));

/** The report search: by attributes from the catalogue, by topic with a turn. */
/** The filters that always show. The others come with "More filters". */
const FIRST = new Set(['name', 'doc_kind', 'published_from', 'published_to']);

@Component({
  selector: 'aia-search',
  standalone: false,
  templateUrl: './search.component.html',
  styleUrls: ['../shared/report-viewer/screen.css', './search.component.css'],
})
export class SearchComponent implements OnInit, OnDestroy {
  private readonly api = inject(ApiService);
  private readonly loader = inject(NgxUiLoaderService);
  private readonly places = inject(SearchPlaceService);
  private readonly router = inject(Router);
  // A browser that two people use keeps a list for each of them. The place is of one user only:
  // another user of the same page gets none, and the place is dropped.
  private readonly userKey = inject(SessionService).state?.user.user_key ?? '';
  private readonly recentKey = `recent-topics.${this.userKey}`;

  readonly areaNames: Record<ResearchArea, string> = {
    equity: 'Equity',
    economics: 'Economics',
    ficc: 'FICC',
  };

  /** The filters that show only when a report has a value for them. */
  readonly statedFields = [
    { name: 'subject', values: 'subjects', label: 'Subject', all: 'All subjects' },
    { name: 'frequency', values: 'frequencies', label: 'Frequency', all: 'All frequencies' },
    { name: 'series', values: 'series', label: 'Series', all: 'All series' },
  ] as const;

  /** What the filter fields hold. */
  filters: Filters = {};
  /** The filters that are used less show. */
  more = false;
  /** The company that is chosen, or the text of a user who chose none yet. */
  company: CompanyOption | string | null = null;
  /** Why the filters were not searched, and at which field. */
  problem: { at: 'company' | 'dates'; text: string } | null = null;
  /** The typed ticker is looked up. */
  looking = Subscription.EMPTY;
  facets: ReportFacets | null = this.places.facets(this.userKey);
  /** The values above came with this visit: until then they may be those of the last one. */
  private facetsRead = false;
  list: ReportList | null = null;
  busy = false;
  failed = false;

  readonly typed = new Subject<string>();
  readonly companyText = (company: CompanyOption | string | null) =>
    typeof company === 'string' ? company : companyName(company);
  readonly companies$ = companyOptions(this.api, this.typed, true);

  topic = '';
  readonly found = new TurnPlace();
  /** The topics that this user searched in this browser, the newest first. */
  recent: string[] = this.readRecent();

  /** How often the user asked for another list, page or topic: the view goes to what came. */
  listMoves = 0;
  searches = 0;
  hitMoves = 0;

  /** The filters of the list that is shown: the page buttons keep to them. */
  private applied: Applied = {};
  /** The same filters in words, for a list with no report. */
  inUse = '';
  private page = 1;
  private loading = Subscription.EMPTY;
  /** The search field of the header, while this screen is open. */
  private navigation = Subscription.EMPTY;
  /** The topic search of the way back, until the server gave it or no longer has it. */
  private wanted: { turnId: string; hitPage: number } | null = null;

  @ViewChild('companyField') private companyField!: ElementRef<HTMLInputElement>;
  @ViewChild('companyList') private companyList!: MatAutocompleteTrigger;
  @ViewChild('fromField') private fromField!: ElementRef<HTMLInputElement>;

  ngOnInit(): void {
    // The way back to this screen shows it as the user left it. Only what the user chose was
    // kept: the rows and the topic search are read from the server again.
    const place = this.places.take(this.userKey);
    if (place) {
      this.filters = place.filters;
      this.more = Object.entries(place.filters).some(([name, value]) => value && !FIRST.has(name));
      this.company = place.company;
      this.applied = place.applied;
      this.inUse = place.inUse;
      this.page = place.page;
      this.hitPages.go(place.hitPage);
      if (place.turnId) {
        // A user who leaves before the read, or whose read failed, finds it at the next return.
        this.wanted = { turnId: place.turnId, hitPage: place.hitPage };
        this.found.show(
          place.turnId,
          (turn) => {
            this.wanted = null;
            this.topic = turn.question ?? '';
          },
          () => (this.wanted = null),
        );
      }
    }
    this.load();
    this.takeTopic();
    this.navigation = this.router.events
      .pipe(filter((event) => event instanceof NavigationEnd))
      .subscribe(() => this.takeTopic());
  }

  /** A topic of the search field in the header is searched once: a reload does not ask again. */
  private takeTopic(): void {
    const { topic, ...rest } = (history.state ?? {}) as { topic?: unknown };
    if (typeof topic !== 'string') return;
    history.replaceState(rest, '');
    if (this.found.busy) return;
    this.topic = topic;
    this.searchTopic();
  }

  ngOnDestroy(): void {
    this.navigation.unsubscribe();
    this.places.keep(this.userKey, {
      filters: this.filters,
      company: this.company,
      applied: this.applied,
      inUse: this.inUse,
      page: this.page,
      turnId: this.found.turn?.turn_id ?? this.wanted?.turnId ?? null,
      hitPage: this.wanted?.hitPage ?? this.hitPages.page(this.hits),
    });
    this.loading.unsubscribe();
    this.looking.unsubscribe();
    this.loader.stop('search');
  }

  get pages(): number {
    return this.list ? lastPage(this.list) : 1;
  }

  /** The reports that the topic search found, each with its snippet. */
  /** The topic results show 10 a page. */
  readonly hitPages = new Pages(10);

  get hits(): NonNullable<Block['report_hit']>[] {
    return (this.found.turn?.blocks ?? []).flatMap((block) => block.report_hit ?? []);
  }

  /** The notices of the server, but for `passage_only`: it speaks of passages, and this screen
   * lists reports. */
  get notices(): Block[] {
    return (this.found.turn?.blocks ?? []).filter(
      (block) => block.kind === 'notice' && block.notice_kind !== 'passage_only',
    );
  }

  /** True when the server sent passages and no report: the ranker gave no score. */
  get unranked(): boolean {
    return (this.found.turn?.blocks ?? []).some((block) => block.kind === 'passage');
  }

  /** The recent topics that hold the typed text. The topic of the field itself is not offered. */
  get matchingRecent(): string[] {
    const typed = this.topic.trim().toLowerCase();
    return this.recent.filter((past) => {
      const text = past.toLowerCase();
      return text.includes(typed) && text !== typed;
    });
  }

  /** A recent topic is searched at once. The last line of the list clears it. */
  picked(id: string): void {
    if (id === 'clear-recent') this.clearRecent();
    else this.searchTopic();
  }

  clearRecent(): void {
    this.recent = [];
    keep(this.recentKey, '[]');
  }

  /** True when a field holds a filter, or the list has one. */
  get filtered(): boolean {
    return [this.company, ...Object.values(this.filters), ...Object.values(this.applied)].some(
      Boolean,
    );
  }

  companyChanged(): void {
    this.looking.unsubscribe();
    this.problem = null;
  }

  search(): void {
    this.companyChanged();
    const { published_from: from, published_to: to } = this.filters;
    if (from && to && from > to) {
      return this.refuse('dates', 'The start date is after the end date.');
    }
    if (typeof this.company !== 'string') return this.apply(this.company);
    const typed = this.company.trim().toLowerCase();
    if (!typed) return this.apply(null);
    // The server looks up two characters or more.
    if (typed.length < 2) return this.refuse('company', CHOOSE_COMPANY);
    this.looking = this.api.searchCompanies(typed, true).subscribe({
      next: ({ items }) => {
        const same = items.filter(({ ticker }) => ticker.toLowerCase() === typed);
        if (same.length !== 1) return this.refuse('company', CHOOSE_COMPANY);
        this.companyList.closePanel();
        this.apply(same[0]);
      },
      error: () => this.refuse('company', 'The company could not be looked up. Try again.'),
    });
  }

  clearFilters(): void {
    if (!this.filtered) return;
    this.filters = {};
    this.company = null;
    this.typed.next(''); // the field offers nothing of the old text
    this.search();
  }

  private refuse(at: 'company' | 'dates', text: string): void {
    this.problem = { at, text };
    (at === 'company' ? this.companyField : this.fromField).nativeElement.focus();
  }

  private apply(company: CompanyOption | null): void {
    this.company = company;
    // A field that is empty or cleared is no filter.
    this.applied = Object.fromEntries(
      Object.entries({ company: company?.company_key, ...this.filters }).filter(
        ([, value]) => value,
      ),
    ) as Applied;
    this.inUse = this.inWords(company);
    this.turnTo(1);
  }

  private inWords(company: CompanyOption | null): string {
    const { research_area, analyst, published_from, published_to } = this.applied;
    const utc = new UtcPipe();
    // The other values are words already.
    const words: Applied = {
      ...this.applied,
      ...(company && { company: company.name }),
      ...(analyst && {
        analyst: this.facets?.analysts.find((one) => one.analyst_key === analyst)?.name ?? analyst,
      }),
      ...(published_from && { published_from: utc.transform(published_from) }),
      ...(published_to && { published_to: utc.transform(published_to) }),
    };
    const parts = (Object.keys(words) as (keyof Applied)[]).map(
      (key) =>
        `${FILTER_NAMES[key]} ${key === 'research_area' ? this.areaNames[research_area!] : words[key]}`,
    );
    return parts.length ? `Filters in use: ${parts.join(', ')}`.replace(/\.?$/, '.') : '';
  }

  /** The user asks for rows: the view goes to them when they are here. */
  turnTo(page: number): void {
    this.listMoves += 1;
    this.show(page);
  }

  private show(page: number): void {
    this.page = page;
    this.load();
  }

  load(): void {
    this.loading.unsubscribe();
    this.busy = true;
    this.failed = false;
    if (!this.facets) this.loader.start('search');
    this.loading = forkJoin({
      facets: this.facets && this.facetsRead ? of(this.facets) : this.api.getReportFacets(),
      list: this.api.listReports({ ...this.applied, page: this.page, page_size: 20 }),
    }).subscribe({
      next: ({ facets, list }) => {
        this.facets = facets;
        this.facetsRead = true;
        this.places.keepFacets(this.userKey, facets);
        // A page after the last one, when the list got shorter: the last page shows.
        const last = lastPage(list);
        if (list.page > last) return this.show(last);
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
    this.wanted = null;
    const others = this.recent.filter((past) => past.toLowerCase() !== question.toLowerCase());
    this.recent = [question, ...others].slice(0, RECENT);
    keep(this.recentKey, JSON.stringify(this.recent));
    this.hitPages.go(1);
    this.searches += 1;
    this.hitMoves += 1;
    // No follow-up shows under the results, so none is asked for.
    this.found.start({ origin: 'search', action: 'topic_search', question, suggestions: false });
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
