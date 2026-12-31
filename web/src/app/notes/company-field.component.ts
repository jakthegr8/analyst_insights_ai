import { Component, ElementRef, inject, Input, ViewChild } from '@angular/core';
import { Subject } from 'rxjs';

import { ApiService } from '../core/api.service';
import { CompanyOption } from '../core/api.types';
import { companyOptions } from '../shared/report-viewer/company-options';
import { companyText } from './note-words';

/** The field that chooses one company of the company list, with a type-ahead. */
@Component({
  selector: 'aia-company-field',
  standalone: false,
  template: `
    <div class="field">
      <label for="notes-company">{{ label }}</label>
      <input
        #field
        id="notes-company"
        type="text"
        maxlength="100"
        autocomplete="off"
        data-testid="notes-company"
        [attr.aria-invalid]="problem ? true : null"
        [attr.aria-describedby]="problem ? 'notes-company-problem' : null"
        [matAutocomplete]="companies"
        [(ngModel)]="company"
        (ngModelChange)="problem = ''"
        (input)="typed.next(field.value)"
      />
      <mat-autocomplete #companies="matAutocomplete" [displayWith]="text">
        @if (options$ | async; as options) {
          @for (option of options; track option.company_key) {
            <mat-option [value]="option">{{ option.name }} ({{ option.ticker }})</mat-option>
          } @empty {
            <mat-option disabled>No company matches</mat-option>
          }
        }
      </mat-autocomplete>
      @if (problem) {
        <p id="notes-company-problem" class="problem" role="alert" data-testid="company-problem">
          {{ problem }}
        </p>
      }
    </div>
  `,
  styleUrls: ['../shared/report-viewer/screen.css', './notes.css'],
  styles: ':host { flex: 1 1 240px; min-width: 0; }',
})
export class CompanyFieldComponent {
  @Input() label = 'Company, if any';
  /** The company that is chosen, or the text of a user who chose none yet. */
  @Input() company: CompanyOption | string | null = null;

  @ViewChild('field', { static: true }) private field!: ElementRef<HTMLInputElement>;

  problem = '';
  readonly typed = new Subject<string>();
  readonly options$ = companyOptions(inject(ApiService), this.typed);
  readonly text = (company: CompanyOption | string | null) =>
    typeof company === 'string' ? company : companyText(company);

  /** The chosen company, or `null` for an empty field. `undefined`: the text names none. */
  read(needed = false): string | null | undefined {
    const { company } = this;
    if (company && typeof company !== 'string') return company.company_key;
    if (!company?.trim() && !needed) return null;
    this.problem = needed
      ? 'Choose a company from the list.'
      : 'Choose a company from the list, or leave the field empty.';
    this.field.nativeElement.focus();
    return undefined;
  }
}
