import { Component, EventEmitter, Input, Output } from '@angular/core';
import { ComponentFixture } from '@angular/core/testing';
import { NgxUiLoaderService } from 'ngx-ui-loader';
import { NEVER } from 'rxjs';

import { ApiService } from '../../core/api.service';
import { Checks, Decline, FeedbackRequest, Source, Suggestion, Turn } from '../../core/api.types';
import { ReportFilesService } from '../../core/report-files.service';
import { TurnRunnerService } from '../../core/turn-runner.service';
import { AskEvent } from '../answer/ask-box.component';
import { SourcesComponent } from '../answer/sources.component';
import { UtcPipe } from '../answer/utc.pipe';
import { AskedPanelComponent } from './asked-panel.component';

/* Stand-ins for the parts of session S7, with the same inputs and outputs. */

@Component({ selector: 'aia-ask-box', standalone: false, template: '' })
export class StubAskBoxComponent {
  @Input() placeholder = '';
  @Input() starters: Suggestion[] = [];
  @Input() busy = false;
  @Input() returned = '';
  @Output() readonly ask = new EventEmitter<AskEvent>();
}

@Component({ selector: 'aia-turn', standalone: false, template: '<ng-content></ng-content>' })
export class StubTurnComponent {
  @Input({ required: true }) turn!: Turn;
  @Input() active: number | null = null;
  @Input() viewLine = true;
  @Output() readonly openSource = new EventEmitter<Source>();
  @Output() readonly stop = new EventEmitter<void>();
  @Output() readonly clearSource = new EventEmitter<void>();
  @Output() readonly again = new EventEmitter<void>();
  @Output() readonly askReports = new EventEmitter<void>();
  @Output() readonly askAllReports = new EventEmitter<void>();
  @Output() readonly chooseOption = new EventEmitter<string>();
  @Output() readonly feedback = new EventEmitter<FeedbackRequest>();
  // eslint-disable-next-line @angular-eslint/no-output-native
  @Output() readonly copy = new EventEmitter<void>();
  readonly showCited = jasmine.createSpy('showCited');
  readonly focusCitation = jasmine.createSpy('focusCitation');
}

@Component({
  selector: 'aia-sources',
  standalone: false,
  template: '',
  providers: [{ provide: SourcesComponent, useExisting: StubSourcesComponent }],
})
export class StubSourcesComponent {
  @Input() sources: Source[] = [];
  @Input() active: number | null = null;
  @Input() labels = false;
  @Output() readonly openReport = new EventEmitter<Source>();
  @Output() readonly choose = new EventEmitter<Source | null>();
  @Output() readonly leave = new EventEmitter<Source>();
  readonly focusActive = jasmine.createSpy('focusActive');
}

@Component({ selector: 'aia-checks', standalone: false, template: '' })
export class StubChecksComponent {
  @Input() checks: Checks | null = null;
  @Input() decline: Decline | null = null;
}

@Component({ selector: 'aia-suggestions', standalone: false, template: '' })
export class StubSuggestionsComponent {
  @Input() items: Suggestion[] = [];
  @Input() ended = true;
  @Input() turn_id: string | null = null;
  @Input() small_talk = false;
  @Output() readonly pick = new EventEmitter<Suggestion>();
}

@Component({ selector: 'aia-mic', standalone: false, template: '' })
export class StubMicComponent {
  @Input() label = '';
  @Input() quiet = false;
  @Output() readonly heard = new EventEmitter<string>();
  @Output() readonly listens = new EventEmitter<boolean>();
}

@Component({ selector: 'aia-read-aloud', standalone: false, template: '' })
export class StubReadAloudComponent {
  @Input() small = false;
  @Input() text = '';
}

/** With the real panel: it holds the stand-ins and nothing of its own. */
export const ANSWER_STUBS = [
  AskedPanelComponent,
  StubAskBoxComponent,
  StubTurnComponent,
  StubSourcesComponent,
  StubChecksComponent,
  StubSuggestionsComponent,
  StubMicComponent,
  StubReadAloudComponent,
  UtcPipe,
];

/** Doubles of the services. A method that a test does not set gives no reply. */
export function serviceDoubles() {
  const api = jasmine.createSpyObj<ApiService>('ApiService', {
    getReport: NEVER,
    listStarters: NEVER,
    getReportFacets: NEVER,
    listReports: NEVER,
    searchCompanies: NEVER,
    getCoverage: NEVER,
    listResults: NEVER,
    getResults: NEVER,
    getMyList: NEVER,
    putMyList: NEVER,
    sendFeedback: NEVER,
    recordCopy: NEVER,
    createTurn: NEVER,
    getTurn: NEVER,
    listConversations: NEVER,
    getConversation: NEVER,
  });
  const runner = jasmine.createSpyObj<TurnRunnerService>('TurnRunnerService', {
    rate: NEVER,
    run: NEVER,
    follow: NEVER,
  });
  const files = jasmine.createSpyObj<ReportFilesService>('ReportFilesService', { get: NEVER });
  const loader = jasmine.createSpyObj<NgxUiLoaderService>('NgxUiLoaderService', ['start', 'stop']);
  const providers = [
    { provide: ApiService, useValue: api },
    { provide: ReportFilesService, useValue: files },
    { provide: TurnRunnerService, useValue: runner },
    { provide: NgxUiLoaderService, useValue: loader },
  ];
  return { api, files, runner, loader, providers };
}

/** The elements of a test identifier, and their text with single spaces. */
export function page(fixture: ComponentFixture<unknown>) {
  const root = fixture.nativeElement as HTMLElement;
  const all = (id: string) => Array.from(root.querySelectorAll<HTMLElement>(`[data-testid="${id}"]`));
  const text = (element: HTMLElement | null | undefined) =>
    (element?.textContent ?? '').replace(/\s+/g, ' ').trim();
  return {
    all,
    has: (id: string) => all(id).length > 0,
    text: (id: string) => text(all(id)[0]),
    texts: (id: string) => all(id).map(text),
    cells: (row: HTMLElement) => Array.from(row.children).map((cell) => text(cell as HTMLElement)),
    everything: () => text(root),
    click: (id: string) => {
      all(id)[0].click();
      fixture.detectChanges();
    },
  };
}
