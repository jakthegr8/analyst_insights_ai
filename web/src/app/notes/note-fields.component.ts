import { Component, ElementRef, inject, Input, ViewChild } from '@angular/core';

import { NoteChange, NoteDetail } from '../core/api.types';
import { CompanyFieldComponent } from './company-field.component';
import { KINDS, today } from './note-words';

/** The fields that every note has, for a new note and for a change of one. */
@Component({
  selector: 'aia-note-fields',
  standalone: false,
  template: `
    <div class="fields">
      <div class="field wide">
        <label for="note-title">Title</label>
        <input
          id="note-title"
          type="text"
          maxlength="200"
          data-testid="note-title"
          [attr.aria-invalid]="missing === 'title' ? true : null"
          [attr.aria-describedby]="missing === 'title' ? 'note-title-problem' : null"
          [(ngModel)]="title"
          (ngModelChange)="missing = ''"
        />
        @if (missing === 'title') {
          <p id="note-title-problem" class="problem" role="alert">Give the note a title.</p>
        }
      </div>
      <div class="field">
        <label for="note-date">Date of the event</label>
        <input
          id="note-date"
          type="date"
          data-testid="note-date"
          [attr.aria-invalid]="missing === 'date' ? true : null"
          [attr.aria-describedby]="missing === 'date' ? 'note-date-problem' : null"
          [(ngModel)]="date"
          (ngModelChange)="missing = ''"
        />
        @if (missing === 'date') {
          <p id="note-date-problem" class="problem" role="alert">Give the date.</p>
        }
      </div>
    </div>
    <div class="fields">
      <aia-company-field [company]="company"></aia-company-field>
      <div class="field people">
        <label for="note-people">People, if you want</label>
        <input
          id="note-people"
          type="text"
          maxlength="200"
          data-testid="note-people"
          [(ngModel)]="people"
        />
      </div>
      <div class="field kind">
        <label for="note-kind">Kind</label>
        <select id="note-kind" data-testid="note-kind" [(ngModel)]="kind">
          @for (one of kinds; track one.value) {
            <option [ngValue]="one.value">{{ one.text }}</option>
          }
        </select>
      </div>
    </div>
  `,
  styleUrls: ['../shared/report-viewer/screen.css', './notes.css'],
})
export class NoteFieldsComponent {
  /** The note to change. Without it the fields start empty, at the date of today. */
  @Input() set note(note: NoteDetail | null) {
    if (!note) return;
    ({ title: this.title, event_date: this.date, people: this.people, kind: this.kind } = note);
    this.company = note.company;
  }

  @ViewChild(CompanyFieldComponent, { static: true }) private companyField!: CompanyFieldComponent;
  private readonly host: ElementRef<HTMLElement> = inject(ElementRef);

  readonly kinds = KINDS;
  title = '';
  date = today();
  people = '';
  kind: NoteDetail['kind'] = 'meeting';
  company: NoteDetail['company'] = null;
  missing: 'title' | 'date' | '' = '';

  /** What the fields hold. `null`: one of them says what is missing. */
  read(): Omit<NoteChange, 'version'> | null {
    const title = this.title.trim();
    if (!title) return this.miss('title');
    if (!this.date) return this.miss('date');
    const company_key = this.companyField.read();
    if (company_key === undefined) return null;
    return {
      title,
      kind: this.kind,
      event_date: this.date,
      company_key,
      people: this.people.trim(),
    };
  }

  private miss(field: 'title' | 'date'): null {
    this.missing = field;
    this.host.nativeElement.querySelector<HTMLElement>(`#note-${field}`)?.focus();
    return null;
  }
}
