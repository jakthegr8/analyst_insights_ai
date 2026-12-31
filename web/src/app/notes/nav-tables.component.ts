import { Component, Input, OnChanges } from '@angular/core';

import { NavModel, NavResult } from '../core/api.types';
import { CURRENCIES, digitsOf, eachYear, inputText, shown, UNITS, valuesOf } from './model-values';

/** From the value of the mine to the NAV per share. The server calculated each figure. */
@Component({
  selector: 'aia-nav-value',
  standalone: false,
  template: `
    <table class="figures" data-testid="nav-value">
      <caption class="hidden">
        Net asset value
      </caption>
      <tbody>
        <tr>
          <th scope="row">The mine, {{ money }} million</th>
          <td>{{ shown(result.nav_mine, digits) }}</td>
        </tr>
        <tr>
          <th scope="row">Less net debt</th>
          <td>{{ shown(result.net_debt, digits) }}</td>
        </tr>
        <tr>
          <th scope="row">The company, {{ money }} million</th>
          <td>{{ shown(result.nav_company, digits) }}</td>
        </tr>
        <tr>
          <th scope="row">Diluted shares, million</th>
          <td>{{ shown(result.shares) }}</td>
        </tr>
        @if (total) {
          <tr class="total">
            <th scope="row">NAV per share, {{ money }}</th>
            <td>{{ shown(result.nav_per_share, 2) }}</td>
          </tr>
        }
      </tbody>
    </table>
  `,
  styleUrls: ['../shared/report-viewer/screen.css', './notes.css'],
})
export class NavValueComponent implements OnChanges {
  @Input({ required: true }) model!: NavModel;
  @Input({ required: true }) result!: NavResult;
  /** False where the page shows the NAV per share by itself. */
  @Input() total = true;
  readonly shown = shown;
  money = '';
  digits = 0;

  ngOnChanges(): void {
    const { nav_mine, net_debt, nav_company } = this.result;
    this.money = CURRENCIES[this.model.currency];
    this.digits = digitsOf([nav_mine, net_debt, nav_company]);
  }
}

/** The NAV per share at other prices (across) and discount rates (down). */
@Component({
  selector: 'aia-nav-sensitivity',
  standalone: false,
  template: `
    <div class="table-frame" role="region" aria-label="NAV per share by price and rate" tabindex="0">
      <table class="figures" data-testid="sensitivity">
        <caption class="small">
          {{ caption }}
        </caption>
        <thead>
          <tr>
            <th scope="col">Discount rate</th>
            @for (head of heads; track $index) {
              <th scope="col">{{ head }}</th>
            }
          </tr>
        </thead>
        <tbody>
          @for (rate of result.rates; track $index; let row = $index) {
            <tr>
              <th scope="row">{{ shown(rate) }}%</th>
              @for (value of result.sensitivity[row]; track $index) {
                <td [class.here]="rate === chosen && result.price_changes[$index] === 0">
                  {{ shown(value, 2) }}
                </td>
              }
            </tr>
          }
        </tbody>
      </table>
    </div>
  `,
  styleUrls: ['../shared/report-viewer/screen.css', './notes.css'],
  styles: `
    caption {
      margin-bottom: 4px;
      text-align: left;
      caption-side: top;
    }
    caption.small {
      display: table-caption;
    }
    .here {
      background: var(--aia-card);
      font-weight: 700;
      color: var(--aia-ink-strong);
    }
  `,
})
export class NavSensitivityComponent implements OnChanges {
  @Input({ required: true }) model!: NavModel;
  @Input({ required: true }) result!: NavResult;
  readonly shown = shown;
  caption = '';
  heads: string[] = [];
  chosen: number | null = null;

  ngOnChanges(): void {
    const { label, unit } = inputText(this.model, 'price');
    const prices = valuesOf(this.model, 'price');
    const [price] = prices;
    this.chosen = valuesOf(this.model, 'discount_rate')[0];
    const one = prices.length === 1 && price !== null;
    this.caption = one ? `${label} in ${unit}, across` : `Change of the ${label} in each year, across`;
    this.heads = this.result.price_changes.map((change) =>
      one
        ? shown(price * (1 + change / 100), 2)
        : `${change > 0 ? '+' : ''}${shown(change)}%`,
    );
  }
}

/** The figures of each year. Before there is a result, only what the inputs give. */
@Component({
  selector: 'aia-nav-years',
  standalone: false,
  template: `
    <div class="table-frame" role="region" aria-label="Year by year" tabindex="0">
      <table class="figures" data-testid="years">
        <thead>
          <tr>
            <th scope="col">{{ money }} million</th>
            @for (year of years; track year) {
              <th scope="col">{{ year }}</th>
            }
          </tr>
        </thead>
        <tbody>
          @for (row of rows; track row.name) {
            <tr [class.total]="row.total">
              <th scope="row">{{ row.name }}</th>
              @for (value of row.values; track $index) {
                <td>{{ shown(value, row.digits) }}</td>
              }
            </tr>
          }
        </tbody>
      </table>
    </div>
  `,
  styleUrls: ['../shared/report-viewer/screen.css', './notes.css'],
})
export class NavYearsComponent implements OnChanges {
  @Input({ required: true }) model!: NavModel;
  @Input() result: NavResult | null = null;
  readonly shown = shown;
  money = '';
  years: number[] = [];
  rows: { name: string; values: (number | null)[]; digits?: number; total?: boolean }[] = [];

  ngOnChanges(): void {
    const { model, result } = this;
    const { first_year, years, unit, currency } = model;
    const none = Array<null>(years).fill(null);
    const capital = result?.capital_spending ?? eachYear(valuesOf(model, 'capital_spending'), years);
    const digits = digitsOf([...(result?.revenue ?? []), ...(result?.cash_flow ?? []), ...capital]);
    this.money = CURRENCIES[currency];
    this.years = none.map((_, at) => first_year + at);
    this.rows = [
      {
        name: `Payable output, million ${UNITS[unit].more}`,
        values: eachYear(valuesOf(model, 'output'), years),
      },
      { name: 'Revenue', values: result?.revenue ?? none, digits },
      { name: 'Operating cost', values: result?.operating_cost ?? none, digits },
      { name: 'Capital spending', values: capital, digits },
      { name: 'Tax', values: result?.tax ?? none, digits },
      { name: 'Cash flow after tax', values: result?.cash_flow ?? none, digits, total: true },
    ];
  }
}
