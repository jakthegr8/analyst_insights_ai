import { Component, inject, OnDestroy, OnInit } from '@angular/core';
import { ActivatedRoute, Router } from '@angular/router';
import { NgxUiLoaderService } from 'ngx-ui-loader';
import { Subscription } from 'rxjs';

import { ApiService } from '../core/api.service';
import { ResultsRow, ResultsSeason } from '../core/api.types';
import {
  asCsv,
  epsLine,
  Filter,
  FILTERS,
  FirstItem,
  GUIDANCE,
  headline,
  readFirst,
  SharedReason,
  sharedReasons,
} from './season-lists';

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
  private readonly router = inject(Router);
  private readonly loader = inject(NgxUiLoaderService);

  readonly guidance = GUIDANCE;
  season: ResultsSeason | null = null;
  busy = false;
  failed = false;
  /** Of the address, so that "back" from a report gives the same list. */
  quarter: string | null = null;
  mine = false;
  sector: string | null = null;
  filter: Filter = FILTERS[0];

  sectors: string[] = [];
  /** The rows of the sector: the counts and the lists are on them. */
  rows: ResultsRow[] = [];
  /** The rows of the table: of the sector and of the filter. */
  shown: ResultsRow[] = [];
  counts: { filter: Filter; count: number }[] = [];
  headline = '';
  line = '';
  first: FirstItem[] = [];
  shared: SharedReason[] = [];

  private readonly address = new Subscription();
  private loading = Subscription.EMPTY;

  ngOnInit(): void {
    this.address.add(
      this.route.queryParamMap.subscribe((query) => {
        this.quarter = query.get('quarter');
        this.mine = query.get('mine') === 'true';
        this.sector = query.get('sector');
        this.load();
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
    if (!this.season) this.loader.start('results');
    this.loading = this.api
      .listResults({ quarter: this.quarter ?? undefined, mine: this.mine || undefined })
      .subscribe({
        next: (season) => {
          this.season = season;
          this.quarter = season.quarter;
          this.show();
          this.finish();
        },
        error: () => {
          this.failed = true;
          this.finish();
        },
      });
  }

  /** A choice goes into the address, and the address loads the list. */
  choose(): void {
    void this.router.navigate([], {
      relativeTo: this.route,
      queryParams: { quarter: this.quarter, mine: this.mine || null, sector: this.sector },
      replaceUrl: true,
    });
  }

  pick(filter: Filter): void {
    this.filter = filter;
    this.shown = this.rows.filter(filter.test);
  }

  download(): void {
    const url = URL.createObjectURL(new Blob([asCsv(this.shown)], { type: 'text/csv' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = `results-${this.quarter}.csv`;
    link.click();
    URL.revokeObjectURL(url);
  }

  private show(): void {
    const all = this.season?.rows ?? [];
    this.sectors = [...new Set(all.flatMap((row) => row.sector ?? []))].sort();
    if (this.sector && !this.sectors.includes(this.sector)) this.sector = null;
    this.rows = this.sector ? all.filter((row) => row.sector === this.sector) : all;
    this.counts = FILTERS.map((filter) => ({
      filter,
      count: this.rows.filter(filter.test).length,
    })).filter(({ filter, count }) => count || filter === FILTERS[0]);
    const still = this.counts.some(({ filter }) => filter === this.filter);
    this.pick(still ? this.filter : FILTERS[0]);
    this.headline = this.season ? headline(this.season, this.rows, this.mine) : '';
    this.line = epsLine(this.rows);
    this.first = readFirst(this.rows);
    this.shared = sharedReasons(this.rows);
  }

  private finish(): void {
    this.busy = false;
    this.loader.stop('results');
  }
}
