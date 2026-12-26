import { formatCurrency, formatNumber, getCurrencySymbol } from '@angular/common';
import { Component, inject, OnDestroy, OnInit, ViewChild } from '@angular/core';
import { Router } from '@angular/router';
import { NgxUiLoaderService } from 'ngx-ui-loader';
import { Subject, Subscription } from 'rxjs';

import { ApiService } from '../core/api.service';
import { Pages } from '../core/pager.component';
import {
  CompanyOption,
  CoverageList,
  CoverageQuery,
  MyList,
  Source,
  Suggestion,
} from '../core/api.types';
import { AskEvent } from '../shared/answer/ask-box.component';
import { textToMark } from '../shared/answer/sources.component';
import { AskedPanelComponent } from '../shared/report-viewer/asked-panel.component';
import { companyName, companyOptions } from '../shared/report-viewer/company-options';
import { TurnPlace } from '../shared/report-viewer/turn-place';

/** The coverage screen: a question box, the rating mix, the coverage list and "My names". */
@Component({
  selector: 'aia-coverage',
  standalone: false,
  templateUrl: './coverage.component.html',
  styleUrls: ['../shared/report-viewer/screen.css', './coverage.component.css'],
})
export class CoverageComponent implements OnInit, OnDestroy {
  private readonly api = inject(ApiService);
  private readonly router = inject(Router);
  private readonly loader = inject(NgxUiLoaderService);

  filters: CoverageQuery = {};
  list: CoverageList | null = null;
  /** The table shows 25 rows a page. The count line and the rating mix are of the whole list. */
  readonly pages = new Pages(25);
  /** How often the user turned the page: the view goes to the first row. */
  listMoves = 0;
  busy = false;
  failed = false;

  myList: MyList | null = null;
  myListFailed = false;
  saving = false;
  saveFailed = false;
  added: CompanyOption | null = null;
  readonly typed = new Subject<string>();
  readonly companyName = companyName;
  readonly companies$ = companyOptions(this.api, this.typed);

  starters: Suggestion[] = [];
  readonly asked = new TurnPlace();
  activeSource: number | null = null;

  @ViewChild(AskedPanelComponent) private panel?: AskedPanelComponent;

  private loading = Subscription.EMPTY;
  private readonly others = new Subscription();

  ngOnInit(): void {
    this.load();
    this.loadMyList();
    this.others.add(
      this.api.listStarters({ screen: 'coverage' }).subscribe({
        next: (list) => (this.starters = list.items),
        error: () => (this.starters = []), // the ask box works without them
      }),
    );
  }

  ngOnDestroy(): void {
    this.loading.unsubscribe();
    this.others.unsubscribe();
    this.loader.stop('coverage');
  }

  load(): void {
    this.loading.unsubscribe();
    this.busy = true;
    this.failed = false;
    if (!this.list) this.loader.start('coverage');
    // A filter that is not chosen is not sent.
    const query = Object.fromEntries(
      Object.entries(this.filters).filter(([, value]) => value),
    ) as CoverageQuery;
    this.loading = this.api.getCoverage(query).subscribe({
      next: (list) => {
        this.list = list;
        this.pages.go(1);
        this.finish();
      },
      error: () => {
        this.failed = true;
        this.finish();
      },
    });
  }

  loadMyList(): void {
    this.myListFailed = false;
    this.others.add(
      this.api.getMyList().subscribe({
        next: (list) => (this.myList = list),
        error: () => (this.myListFailed = true),
      }),
    );
  }

  add(company: CompanyOption): void {
    const keys = this.myKeys();
    if (!keys.includes(company.company_key)) this.save([...keys, company.company_key]);
    // The field is empty again for the next company, after the library has set its own value.
    setTimeout(() => (this.added = null));
  }

  remove(company: CompanyOption): void {
    this.save(this.myKeys().filter((key) => key !== company.company_key));
  }

  ask(event: AskEvent): void {
    this.activeSource = null;
    this.asked.start({
      origin: 'coverage',
      question: event.text,
      conversation_id: this.asked.conversationId,
      suggestion_id: event.suggestion_id ?? null,
    });
  }

  openCitation(source: Source): void {
    this.activeSource = source.no;
    this.panel?.focusActive();
  }

  openReport(source: Source): void {
    if (!source.document_id) return;
    void this.router.navigate(['/reports', source.document_id], {
      queryParams: { page: source.page_from },
      state: { highlight: textToMark(source) },
    });
  }

  money(value: number | null, currency: string | null): string {
    if (value === null) return 'None';
    return currency
      ? formatCurrency(value, 'en-US', getCurrencySymbol(currency, 'wide'), currency)
      : formatNumber(value, 'en-US', '1.2-2');
  }

  private myKeys(): string[] {
    return (this.myList?.companies ?? []).map((company) => company.company_key);
  }

  private save(companyKeys: string[]): void {
    this.saving = true;
    this.saveFailed = false;
    this.others.add(
      this.api.putMyList({ company_keys: companyKeys }).subscribe({
        next: (list) => {
          this.myList = list;
          this.saving = false;
          if (this.filters.mine) this.load();
        },
        error: () => {
          this.saving = false;
          this.saveFailed = true;
        },
      }),
    );
  }

  private finish(): void {
    this.busy = false;
    this.loader.stop('coverage');
  }
}
