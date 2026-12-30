import { formatNumber } from '@angular/common';
import {
  afterNextRender,
  Component,
  ElementRef,
  inject,
  Injector,
  OnDestroy,
  OnInit,
  QueryList,
  ViewChild,
  ViewChildren,
} from '@angular/core';
import { ActivatedRoute, Router } from '@angular/router';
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
  private readonly route = inject(ActivatedRoute);
  readonly router = inject(Router);
  private readonly injector = inject(Injector);
  private readonly loader = inject(NgxUiLoaderService);

  /** Of the address, so that "back" from a report gives the same list. */
  filters: CoverageQuery = {};
  /** A part of a name, or the start of a ticker. The screen looks it up in the rows itself. */
  company = '';
  readonly looked = new Subject<string>();
  readonly listed$ = companyOptions(this.api, this.looked);
  list: CoverageList | null = null;
  /** The rows of the company look-up, and the counts of these rows. */
  rows: CoverageList['rows'] = [];
  mix: CoverageList['rating_mix'] = [];
  restricted = 0;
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
  /** What happened to the list last. */
  namesNote = '';
  /** The company that was removed last, and its place: "Undo" puts it back there. */
  removed: { company: CompanyOption; at: number } | null = null;
  readonly typed = new Subject<string>();
  readonly companyName = companyName;
  readonly companies$ = companyOptions(this.api, this.typed);

  starters: Suggestion[] = [];
  readonly asked = new TurnPlace(true);
  activeSource: number | null = null;

  @ViewChild(AskedPanelComponent) private panel?: AskedPanelComponent;
  @ViewChild('companyField') private addField?: ElementRef<HTMLElement>;
  @ViewChildren('removeButton') private removeButtons!: QueryList<ElementRef<HTMLElement>>;

  private loading = Subscription.EMPTY;
  private readonly others = new Subscription();
  /** The filters of the last call. */
  private sent = '';

  ngOnInit(): void {
    this.others.add(
      this.route.queryParamMap.subscribe((query) => {
        this.filters = {
          sector: query.get('sector') ?? undefined,
          rating: query.get('rating') ?? undefined,
          analyst: query.get('analyst') ?? undefined,
          mine: query.get('mine') === 'true' || undefined,
        };
        this.company = query.get('company') ?? '';
        // Another company only is no reason for a call: the rows are here.
        if (JSON.stringify(this.filters) === this.sent) this.show();
        else this.load();
      }),
    );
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

  /** A choice goes into the address, and the address loads the list. */
  choose(): void {
    const { sector, rating, analyst, mine } = this.filters;
    void this.router.navigate([], {
      relativeTo: this.route,
      queryParams: { company: this.company.trim() || null, sector, rating, analyst, mine: mine || null },
      replaceUrl: true,
    });
  }

  /** The rows of the company look-up, from the first page. */
  show(): void {
    const text = this.company.trim().toLowerCase();
    this.rows = (this.list?.rows ?? []).filter(
      (row) =>
        row.company_name.toLowerCase().includes(text) || row.ticker.toLowerCase().startsWith(text),
    );
    this.restricted = this.rows.filter((row) => row.restricted).length;
    this.mix = (this.list?.rating_mix ?? []).map((part) => ({
      ...part,
      count: this.rows.filter((row) => row.rating_code === part.rating_code).length,
    }));
    this.pages.go(1);
  }

  load(): void {
    this.loading.unsubscribe();
    this.busy = true;
    this.failed = false;
    if (!this.list) this.loader.start('coverage');
    this.sent = JSON.stringify(this.filters);
    // A filter that is not chosen is not sent.
    const query = Object.fromEntries(
      Object.entries(this.filters).filter(([, value]) => value),
    ) as CoverageQuery;
    this.loading = this.api.getCoverage(query).subscribe({
      next: (list) => {
        this.list = list;
        this.show();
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
    if (keys.includes(company.company_key)) {
      this.namesNote = `${company.name} is already on your list.`;
      this.removed = null;
    } else {
      this.save([...keys, company.company_key]);
    }
    // The field is empty again for the next company, after the library has set its own value.
    setTimeout(() => (this.added = null));
  }

  remove(company: CompanyOption): void {
    const keys = this.myKeys();
    const at = keys.indexOf(company.company_key);
    keys.splice(at, 1);
    this.save(keys, `${company.name} was removed from your list.`, {
      company,
      at,
    });
  }

  undo(): void {
    if (!this.removed) return;
    const { company, at } = this.removed;
    const keys = this.myKeys();
    keys.splice(at, 0, company.company_key);
    this.save(keys, `${company.name} is back on your list.`, null, at);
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
      state: { highlight: textToMark(source), back: this.router.url },
    });
  }

  money(value: number | null, currency: string | null): string {
    if (value === null) return 'None';
    // The code and not a sign, as in the answers: "$" does not tell USD from CAD.
    return `${currency ?? ''} ${formatNumber(value, 'en-US', '1.2-2')}`.trim();
  }

  private myKeys(): string[] {
    return (this.myList?.companies ?? []).map((company) => company.company_key);
  }

  /** `note` and `removed` are for the time after the save. `at`: the place in the list of a user
   * whose button goes away with the save. */
  private save(
    companyKeys: string[],
    note = '',
    removed: CoverageComponent['removed'] = null,
    at = removed?.at ?? 0,
  ): void {
    if (this.saving) return;
    this.saving = true;
    this.saveFailed = false;
    this.others.add(
      this.api.putMyList({ company_keys: companyKeys }).subscribe({
        next: (list) => {
          const focused = document.activeElement;
          this.myList = list;
          this.namesNote = note;
          this.removed = removed;
          this.saving = false;
          afterNextRender(
            () => {
              if (focused?.isConnected === false) this.focusName(at);
            },
            { injector: this.injector },
          );
          if (this.filters.mine) this.load();
        },
        error: () => {
          this.saving = false;
          this.saveFailed = true;
        },
      }),
    );
  }

  /** The button at this place, or the one before it, or the field when the list is empty. */
  private focusName(at: number): void {
    const button = this.removeButtons.get(at) ?? this.removeButtons.get(at - 1) ?? this.addField;
    button?.nativeElement.focus();
  }

  private finish(): void {
    this.busy = false;
    this.loader.stop('coverage');
  }
}
