import { HttpErrorResponse } from '@angular/common/http';
import { Component, inject, ViewChild } from '@angular/core';
import { Router } from '@angular/router';

import { ApiService } from '../core/api.service';
import { ModelRequest } from '../core/api.types';
import { ICONS } from '../core/chat-frame/icons';
import { SessionService } from '../core/session.service';
import { CompanyFieldComponent } from './company-field.component';
import { CURRENCIES, UNITS } from './model-values';
import { messageOf } from './note-words';

/** A new NAV model: what it is of. The page of the model then reads the notes for its inputs. */
@Component({
  selector: 'aia-model-new',
  standalone: false,
  templateUrl: './model-new.component.html',
  styleUrls: ['../shared/report-viewer/screen.css', './notes.css'],
})
export class ModelNewComponent {
  private readonly api = inject(ApiService);
  private readonly router = inject(Router);
  readonly session = inject(SessionService);

  readonly icons = ICONS;
  readonly currencies = Object.entries(CURRENCIES) as [ModelRequest['currency'], string][];
  readonly units = Object.entries(UNITS).map(([value, { one }]) => ({ value, text: one }));

  name = '';
  metal = '';
  unit: ModelRequest['unit'] = 'lb';
  currency: ModelRequest['currency'] = 'USD';
  firstYear: number | null = new Date().getUTCFullYear() + 1;
  years: number | null = 10;
  busy = false;
  problem = '';

  @ViewChild(CompanyFieldComponent) private company?: CompanyFieldComponent;

  save(): void {
    if (this.busy) return;
    this.problem = this.missing();
    const company_key = this.problem ? null : this.company?.read(true);
    if (!company_key) return;
    this.busy = true;
    this.api
      .createModel({
        name: this.name.trim(),
        company_key,
        currency: this.currency,
        metal: this.metal.trim(),
        unit: this.unit,
        first_year: this.firstYear!,
        years: this.years!,
      })
      .subscribe({
        next: ({ model }) =>
          void this.router.navigate(['/notes/models', model.model_id], {
            state: { look: true },
            replaceUrl: true,
          }),
        error: (error: HttpErrorResponse) => {
          this.busy = false;
          this.problem = messageOf(error);
        },
      });
  }

  private missing(): string {
    const whole = (value: number | null, from: number, to: number) =>
      value !== null && Number.isInteger(value) && value >= from && value <= to;
    if (!this.name.trim()) return 'Give the model a name.';
    if (!this.metal.trim()) return 'Name the metal.';
    if (!whole(this.firstYear, 2000, 2100)) return 'Give a first year from 2000 to 2100.';
    if (!whole(this.years, 1, 40)) return 'Give a number of years from 1 to 40.';
    return '';
  }
}
