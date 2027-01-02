import { Component, inject, OnDestroy, OnInit } from '@angular/core';
import { ActivatedRoute, Router } from '@angular/router';
import { NgxUiLoaderService } from 'ngx-ui-loader';
import { Subscription } from 'rxjs';

import { ApiService } from '../core/api.service';
import { ResultsRow, ResultsSeason } from '../core/api.types';
import { Pages } from '../core/pager.component';
import {
  asCsv,
  epsLine,
  Filter,
  FILTERS,
  FirstItem,
  GUIDANCE,
  headline,
  named,
  readFirst,
  SharedReason,
  sharedReasons,
  Sort,
  SortColumn,
  sorted,
  SORTS,
} from './season-lists';

/** The filters that have a tab of their own. */
const TABBED = ['raised', 'lowered'];

/** The results screen: every company of a quarter (docs/specs/17-results.md). */
@Component({
  selector: 'aia-results-season',
  standalone: false,
  templateUrl: './results-season.component.html',
  styleUrls: ['../shared/report-viewer/screen.css', './results.css'],
})
export class ResultsSeasonComponent implements OnInit, OnDestroy {
  private readonly api = inject(ApiService);
  private readonly route = inject(ActivatedRoute);
  readonly router = inject(Router);
  private readonly loader = inject(NgxUiLoaderService);

  readonly guidance = GUIDANCE;
  readonly sortable: { column: SortColumn; label: string }[] = [
    { column: 'revenue', label: 'Revenue against ours' },
    { column: 'eps', label: 'EPS against ours' },
  ];
  season: ResultsSeason | null = null;
  busy = false;
  failed = false;
  /** Of the address, from here to `find`, so that "back" from a report gives the same list. */
  quarter: string | null = null;
  mine = false;
  sector: string | null = null;
  filter: Filter = FILTERS[0];
  sort: Sort | null = null;
  /** The words of the company that the user looks for. */
  find = '';

  sectors: string[] = [];
  /** The rows of the sector: the counts and the lists are on them. */
  rows: ResultsRow[] = [];
  /** The rows of the table: of the sector, the filter and the words, in the chosen order. */
  shown: ResultsRow[] = [];
  /** The table shows 25 rows a page. The counts, the order and the file are of the whole list. */
  readonly pages = new Pages(25);
  /** How often the user turned the page: the view goes to the first row. */
  listMoves = 0;
  /** The filters of the field "Show": those with a tab are not in it. */
  others: { filter: Filter; count: number }[] = [];
  /** The lists over the table, one open at a time. A list with nothing in it has no tab. */
  tabs: { key: string; label: string; count: number }[] = [];
  /** The open list that is not the table. */
  list: 'first' | 'shared' | null = null;
  headline = '';
  line = '';
  first: FirstItem[] = [];
  shared: SharedReason[] = [];
  /** The shared reasons that show all their companies. */
  readonly opened = new Set<string>();

  /** The quarter and the list of companies that were asked of the server last. */
  private asked = '';
  private readonly address = new Subscription();
  private loading = Subscription.EMPTY;

  ngOnInit(): void {
    this.address.add(
      this.route.queryParamMap.subscribe((query) => {
        this.quarter = query.get('quarter');
        this.mine = query.get('mine') === 'true';
        this.sector = query.get('sector');
        this.filter = FILTERS.find(({ key }) => key === query.get('filter')) ?? FILTERS[0];
        this.sort = SORTS.find((one) => one === query.get('sort')) ?? null;
        this.find = query.get('find') ?? '';
        this.pages.go(parseInt(query.get('page') ?? '', 10) || 1);
        const list = query.get('list');
        this.list = list === 'first' || list === 'shared' ? list : null;
        // Only the quarter and "My names" need the server. A list on its way shows itself.
        if (this.asked !== `${this.quarter} ${this.mine}`) this.load();
        else if (!this.busy && !this.failed) this.show();
      }),
    );
  }

  ngOnDestroy(): void {
    this.address.unsubscribe();
    this.loading.unsubscribe();
    this.loader.stop('results');
  }

  load(): void {
    this.loading.unsubscribe();
    this.busy = true;
    this.failed = false;
    this.asked = `${this.quarter} ${this.mine}`;
    if (!this.season) this.loader.start('results');
    this.loading = this.api
      .listResults({ quarter: this.quarter ?? undefined, mine: this.mine || undefined })
      .subscribe({
        next: (season) => {
          this.season = season;
          this.quarter = season.quarter;
          this.asked = `${this.quarter} ${this.mine}`;
          this.show();
          this.finish();
        },
        error: () => {
          this.failed = true;
          this.finish();
        },
      });
  }

  turnTo(page: number): void {
    this.listMoves += 1;
    this.choose(page);
  }

  /** A choice goes into the address, and the address shows the list, from its first page. */
  choose(page = 1): void {
    void this.router.navigate([], {
      relativeTo: this.route,
      queryParams: {
        quarter: this.quarter,
        mine: this.mine || null,
        sector: this.sector,
        filter: this.filter === FILTERS[0] ? null : this.filter.key,
        sort: this.sort,
        find: this.find || null,
        list: this.list,
        page: page > 1 ? page : null,
      },
      replaceUrl: true,
    });
  }

  /** The key of the open tab. */
  get open(): string {
    return this.list ?? (TABBED.includes(this.filter.key) ? this.filter.key : 'all');
  }

  openTab(key: string): void {
    this.list = key === 'first' || key === 'shared' ? key : null;
    if (!this.list) this.filter = FILTERS.find((one) => one.key === key) ?? FILTERS[0];
    this.choose();
  }

  /** The largest first, then the smallest first, then the order of the names again. */
  sortBy(column: SortColumn): void {
    const way = this.wayOf(column);
    this.sort =
      way === 'ascending' ? null : `${column}-${way === 'descending' ? 'ascending' : 'descending'}`;
    this.choose();
  }

  wayOf(column: SortColumn): 'ascending' | 'descending' | null {
    if (!this.sort?.startsWith(column)) return null;
    return this.sort.endsWith('ascending') ? 'ascending' : 'descending';
  }

  /** Of the list that is loaded: after a failed load the field names another quarter. */
  download(): void {
    const quarter = this.season?.quarters.find(({ value }) => value === this.season?.quarter);
    const url = URL.createObjectURL(new Blob([asCsv(this.shown, quarter?.label ?? '')], { type: 'text/csv' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = `results-${this.season?.quarter}.csv`;
    link.click();
    URL.revokeObjectURL(url);
  }

  toggle(reason: string): void {
    if (!this.opened.delete(reason)) this.opened.add(reason);
  }

  private show(): void {
    const all = this.season?.rows ?? [];
    this.sectors = [...new Set(all.flatMap((row) => row.sector ?? []))].sort();
    if (this.sector && !this.sectors.includes(this.sector)) this.sector = null;
    this.rows = this.sector ? all.filter((row) => row.sector === this.sector) : all;
    const counts = FILTERS.map((filter) => ({
      filter,
      count: this.rows.filter(filter.test).length,
    })).filter(({ filter, count }) => count || filter === FILTERS[0]);
    this.others = counts.filter(({ filter }) => !TABBED.includes(filter.key));
    const still = counts.some(({ filter }) => filter === this.filter);
    if (!still) this.filter = FILTERS[0];
    const shown = this.rows.filter((row) => this.filter.test(row) && named(row, this.find));
    this.shown = sorted(shown, this.sort);
    this.headline = this.season ? headline(this.season, this.rows, this.mine) : '';
    this.line = epsLine(this.rows);
    this.first = readFirst(this.rows);
    this.shared = sharedReasons(this.rows);
    const tab = (key: string, label: string, count: number) => ({ key, label, count });
    this.tabs = [
      tab('all', 'All companies', this.rows.length),
      tab('first', 'Read first', this.first.length),
      ...counts
        .filter(({ filter }) => TABBED.includes(filter.key))
        .map(({ filter, count }) => tab(filter.key, filter.label, count)),
      tab('shared', 'Shared reasons', this.shared.length),
    ].filter(({ key, count }) => count || key === 'all');
    if (!this.tabs.some(({ key }) => key === this.list)) this.list = null;
  }

  private finish(): void {
    this.busy = false;
    this.loader.stop('results');
  }
}
