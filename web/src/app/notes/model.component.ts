import { HttpErrorResponse } from '@angular/common/http';
import { Component, ElementRef, inject, OnDestroy, OnInit } from '@angular/core';
import { ActivatedRoute, Router } from '@angular/router';
import { NgxUiLoaderService } from 'ngx-ui-loader';
import { catchError, concatMap, EMPTY, Subject, Subscription, tap } from 'rxjs';

import { ApiService } from '../core/api.service';
import { InputChange, InputName, ModelDetail, NavInput, NavModel } from '../core/api.types';
import { ICONS } from '../core/chat-frame/icons';
import { SessionService } from '../core/session.service';
import { placeParams } from '../shared/answer/sources.component';
import {
  CURRENCIES,
  inputText,
  lostSource,
  numberOf,
  plain,
  problemOf,
  shown,
  taskOf,
  wayOf,
  yearRanges,
} from './model-values';
import { codeOf, fileMessageOf, messageOf, save } from './note-words';

/** The fields that the user opened for one input: one field, or one for each year. */
interface Fields {
  each: boolean;
  texts: string[];
}

/** One change of an input. Without it, the application looks in the notes once more. */
type Work = InputChange | null;

/** A NAV model: each input with its value, its state and its source, and the result. */
@Component({
  selector: 'aia-model',
  standalone: false,
  templateUrl: './model.component.html',
  styleUrls: ['../shared/report-viewer/screen.css', './notes.css', './model.component.css'],
})
export class ModelComponent implements OnInit, OnDestroy {
  private readonly api = inject(ApiService);
  private readonly route = inject(ActivatedRoute);
  readonly router = inject(Router);
  private readonly loader = inject(NgxUiLoaderService);
  private readonly host: ElementRef<HTMLElement> = inject(ElementRef);
  readonly session = inject(SessionService);

  readonly icons = ICONS;
  readonly shown = shown;
  readonly wayOf = wayOf;
  readonly placeParams = placeParams;
  readonly lostSource = lostSource;
  readonly taskOf = taskOf;
  readonly delete = () => this.api.deleteModel(this.modelId);

  modelId = '';
  detail: ModelDetail | null = null;
  problem = '';
  gone = false;

  /** The fields that are open, by input. */
  readonly open = new Map<InputName, Fields>();
  /** The text of a single field that is always open, while it is not saved. */
  readonly texts = new Map<InputName, string>();
  /** The proposal that the user chose of several. */
  readonly chosen = new Map<InputName, number>();
  readonly problems = new Map<InputName, string>();
  /** The input that is saved now. */
  saving: InputName | null = null;
  looking = false;
  lookProblem = '';
  /** Another window changed the model, or the notes were read again. */
  said = '';

  drafting = false;
  draftProblem = '';
  fetching = false;
  fetchProblem = '';

  /** One after the other: each change names the version that the last one made. */
  private readonly work = new Subject<Work>();
  private readonly address = new Subscription();
  private loading = Subscription.EMPTY;

  ngOnInit(): void {
    this.address.add(this.work.pipe(concatMap((one) => this.run(one))).subscribe());
    this.address.add(
      this.route.paramMap.subscribe((path) => {
        this.modelId = path.get('model_id') ?? '';
        this.detail = null;
        // A new model: the page looks in the notes once. A reload does not.
        const { look, ...rest } = history.state ?? {};
        if (look) history.replaceState(rest, '');
        this.load(!!look);
      }),
    );
  }

  ngOnDestroy(): void {
    this.address.unsubscribe();
    this.loading.unsubscribe();
    this.loader.stop('model');
  }

  load(thenLook = false): void {
    this.loading.unsubscribe();
    this.problem = '';
    if (!this.detail) this.loader.start('model');
    this.loading = this.api.getModel(this.modelId).subscribe({
      next: (detail) => {
        this.loader.stop('model');
        this.detail = detail;
        if (thenLook) this.look();
      },
      error: (error: HttpErrorResponse) => {
        this.loader.stop('model');
        this.gone = error.status === 404 || error.status === 403;
        this.problem = messageOf(error);
      },
    });
  }

  get mayChange(): boolean {
    return this.session.notes === 'own';
  }

  money(model: NavModel): string {
    return CURRENCIES[model.currency];
  }

  text(model: NavModel, name: InputName): { label: string; unit: string } {
    return inputText(model, name);
  }

  ranges(model: NavModel, values: (number | null)[]): { years: string; value: number | null }[] {
    return yearRanges(values, model.first_year);
  }

  years(model: NavModel): number[] {
    return Array.from({ length: model.years }, (_, at) => model.first_year + at);
  }

  /** One value that the user types has its field open at all times. */
  hasField(input: NavInput): boolean {
    return (
      this.mayChange &&
      !this.open.has(input.name) &&
      wayOf(input.name) !== 'years' &&
      input.values.length === 1 &&
      (input.state === 'typed' || input.state === 'blank' || lostSource(input))
    );
  }

  fieldText(input: NavInput): string {
    return this.texts.get(input.name) ?? plain(input.values[0]);
  }

  /** The user leaves a field that is always open, or presses Enter in it. */
  commit(input: NavInput, evenSame = false): void {
    const { name } = input;
    const value = numberOf(this.fieldText(input));
    if (!this.accepts(name, [value])) return;
    if (value === input.values[0] && !evenSame) {
      this.texts.delete(name);
      return;
    }
    this.work.next({ name, values: [value!] });
  }

  /** Opens the fields of an input: one, or one for each year. */
  change(input: NavInput, each = input.values.length > 1 || wayOf(input.name) === 'years'): void {
    const { model } = this.detail!;
    const known = input.proposals.length === 1 ? input.proposals[0].values : input.values;
    const typed = this.open.get(input.name)?.texts;
    const texts = typed ?? (this.texts.has(input.name) ? [this.texts.get(input.name)!] : null);
    const now = texts ?? known.map(plain);
    this.problems.delete(input.name);
    this.open.set(input.name, {
      each,
      texts: !each ? [now[0]] : now.length === 1 ? Array(model.years).fill(now[0]) : now,
    });
    this.focus(input.name);
  }

  close(name: InputName): void {
    this.open.delete(name);
    this.problems.delete(name);
    this.focus(name);
  }

  saveFields(name: InputName): void {
    const values = this.open.get(name)!.texts.map(numberOf);
    if (this.accepts(name, values)) this.work.next({ name, values: values as (number | null)[] });
  }

  approve(input: NavInput): void {
    const proposal = input.proposals.length === 1 ? 0 : this.chosen.get(input.name);
    if (proposal !== undefined) this.work.next({ name: input.name, proposal });
  }

  look(): void {
    if (this.looking) return;
    this.looking = true;
    this.lookProblem = this.said = '';
    this.work.next(null);
  }

  /** The inputs that the server waits for, in the order of the table. */
  get waiting(): NavInput[] {
    const { model, waiting } = this.detail!;
    return model.inputs.filter(({ name }) => waiting.includes(name));
  }

  /** Moves to the first control of an input. */
  focus(name: InputName): void {
    setTimeout(() => {
      const row = this.host.nativeElement.querySelector<HTMLElement>(`#input-${name}`);
      const fields = this.host.nativeElement.querySelector<HTMLElement>(`#fields-${name}`);
      const control = (fields ?? row)?.querySelector<HTMLElement>('input, button');
      row?.scrollIntoView({ block: 'center' });
      control?.focus({ preventScroll: true });
    });
  }

  write(): void {
    if (this.drafting) return;
    this.drafting = true;
    this.draftProblem = '';
    this.api.createDraft(this.modelId).subscribe({
      next: ({ draft_id }) => void this.router.navigate(['/notes/drafts', draft_id]),
      error: (error: HttpErrorResponse) => {
        this.drafting = false;
        this.draftProblem = messageOf(error);
      },
    });
  }

  download(): void {
    if (this.fetching) return;
    this.fetching = true;
    this.fetchProblem = '';
    this.api.getModelWorkbook(this.modelId).subscribe({
      next: (file) => {
        this.fetching = false;
        save(file, `${this.detail!.model.name}.xlsx`);
      },
      error: async (error: HttpErrorResponse) => {
        this.fetching = false;
        this.fetchProblem = await fileMessageOf(error);
      },
    });
  }

  toList(): void {
    void this.router.navigateByUrl('/notes?tab=models');
  }

  private accepts(name: InputName, values: (number | null | undefined)[]): boolean {
    const problem = problemOf(name, values);
    if (problem) this.problems.set(name, problem);
    else this.problems.delete(name);
    return !problem;
  }

  private run(change: Work) {
    const { version } = this.detail!.model;
    this.saving = change?.name ?? null;
    if (change) this.said = '';
    const request = change
      ? this.api.updateModel(this.modelId, { version, inputs: [change] })
      : this.api.proposeInputs(this.modelId);
    return request.pipe(
      tap((detail) => {
        this.detail = detail;
        this.done();
        if (change) {
          this.open.delete(change.name);
          // The user may have typed on while the value was saved.
          const typed = this.texts.get(change.name);
          if (typed !== undefined && numberOf(typed) === change.values?.[0]) {
            this.texts.delete(change.name);
          }
          this.chosen.delete(change.name);
        } else {
          this.said = 'Your notes were read again.';
        }
      }),
      catchError((error: HttpErrorResponse) => {
        this.done();
        const message = messageOf(error);
        if (codeOf(error) === 'changed_meanwhile') {
          this.said = message;
          this.chosen.clear();
          this.load();
        } else if (change) {
          this.problems.set(change.name, message);
        } else {
          this.lookProblem = message;
        }
        return EMPTY;
      }),
    );
  }

  private done(): void {
    this.saving = null;
    this.looking = false;
  }
}
