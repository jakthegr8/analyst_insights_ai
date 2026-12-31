import { HttpErrorResponse } from '@angular/common/http';
import { DestroyRef, inject } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { ActivatedRoute, Router } from '@angular/router';
import { NgxUiLoaderService } from 'ngx-ui-loader';
import { catchError, finalize, forkJoin, merge, of, Subscription } from 'rxjs';

import { ApiService } from '../../core/api.service';
import {
  AnswerFrom,
  Brief,
  ConversationSummary,
  FeedbackRequest,
  Source,
  Suggestion,
  Turn,
  TurnRequest,
} from '../../core/api.types';
import { ConversationListService } from '../../core/conversation-list.service';
import { rated, ShownTurn, TurnRunnerService } from '../../core/turn-runner.service';
import { waitText } from '../../core/wait-text';
import { AskBoxComponent, AskEvent } from './ask-box.component';
import { placeParams, textToMark } from './sources.component';

const COPY_PROBLEM =
  'The answer is on the clipboard, but the copy was not saved to the record. Copy it again.';

/** The field of a request that reads notes. A question on reports is sent as it always was. */
function readsNotes(from: AnswerFrom | undefined): Pick<TurnRequest, 'sources'> {
  return from && from !== 'reports' ? { sources: from } : {};
}

/**
 * The conversation of an ask screen: its turns, its place in the address, the scope of the next
 * question and the list of the user's conversations (docs/specs/09-web-ui.md). The ask screen
 * and the chat screen use it, each with its own layout. Make it in a field of the component and
 * call `start` in `ngOnInit`: it stops when the component is destroyed.
 */
export class Conversation {
  private readonly api = inject(ApiService);
  private readonly list = inject(ConversationListService);
  private readonly runner = inject(TurnRunnerService);
  private readonly router = inject(Router);
  private readonly route = inject(ActivatedRoute);
  private readonly loader = inject(NgxUiLoaderService);

  starters: Suggestion[] = [];
  /** The brief on "my names", for the screen with no turn. `null`: it is not there. */
  brief: Brief | null = null;
  /** `getBrief` failed. The rest of the screen works. */
  briefFailed = false;
  /** `null` until the list is loaded. */
  conversations: ConversationSummary[] | null = null;
  conversationId: string | null = null;
  /** The turns of the conversation, newest first. */
  turns: ShownTurn[] = [];
  /** The turn whose sources and checks the screen shows. */
  selectedId: string | null = null;
  activeSource: number | null = null;

  /** The report of the opened conversation, which the scope control offers. */
  reportId: string | null = null;
  /** The next question covers only `reportId`. */
  oneReport = false;
  /** What the next question reads. Each new conversation starts at the reports. */
  answerFrom: AnswerFrom = 'reports';

  busy = false;
  /** The server asked to wait after too many questions: no question goes out. */
  held = false;
  /** An earlier conversation is on its way from the server. */
  loading = false;
  message = '';
  /** A copy that the server did not take, and its turn. */
  problem: { turn_id: string; text: string } | null = null;
  /** Set when a read call failed: what "Try again" does. */
  retry: (() => void) | null = null;
  /** What the failed read call was to load. */
  retryText = '';

  private box?: AskBoxComponent;
  private run?: Subscription;
  /** The question on its way, until its turn shows. A stop gives it back to the box. */
  private waiting: string | null = null;
  private holdTimer?: ReturnType<typeof setTimeout>;
  private opening?: Subscription;
  private address?: Subscription;

  constructor() {
    this.list.deleted.pipe(takeUntilDestroyed()).subscribe((id) => {
      this.conversations = this.conversations?.filter((item) => item.conversation_id !== id) ?? null;
      if (id === this.conversationId) this.clear();
    });
    inject(DestroyRef).onDestroy(() => {
      this.address?.unsubscribe();
      clearTimeout(this.holdTimer);
      this.stop();
      this.loader.stop('ask');
    });
  }

  get selected(): ShownTurn | undefined {
    return this.turns.find((turn) => turn.turn_id === this.selectedId);
  }

  /** `box`: the ask box of the screen. A question that was not sent goes back into it. */
  start(box: AskBoxComponent): void {
    this.box = box;
    this.load();
    // The address holds the conversation, so that Back and a reload show it again.
    this.address = this.route.queryParamMap.subscribe((query) => {
      const id = query.get('conversation');
      if (id === this.conversationId) return;
      if (!id) return this.clear();
      this.conversationId = id;
      this.open(id);
    });
    // The report screen hands over a question for all reports. A reload does not ask it again.
    // A note hands over that the next question reads the notes, and the list of notes hands over both.
    const { question, answerFrom, ...rest } = history.state ?? {};
    if (answerFrom) {
      history.replaceState({ ...rest, ...(question && { question }) }, '');
      this.answerFrom = answerFrom;
    }
    if (typeof question === 'string') {
      history.replaceState(rest, '');
      this.send({ question, ...readsNotes(answerFrom) });
    }
  }

  load(): void {
    this.retry = null;
    this.loader.start('ask');
    // Each part shows when it came, also when another one failed.
    forkJoin([
      this.api.listStarters({ screen: 'ask' }).pipe(catchError(() => of(null))),
      this.list.read().pipe(catchError(() => of(null))),
      this.api.getBrief().pipe(catchError(() => of(null))),
    ])
      .pipe(finalize(() => this.loader.stop('ask')))
      .subscribe(([starters, conversations, brief]) => {
        this.starters = starters?.items ?? [];
        this.conversations = conversations;
        this.brief = brief;
        this.briefFailed = !brief;
        const failed = [!starters && 'starter questions', !conversations && 'your conversations']
          .filter(Boolean)
          .join(' and ');
        if (!failed) return;
        this.retryText = `${starters ? 'Your conversations' : `The ${failed}`} could not be loaded.`;
        this.retry = () => this.load();
      });
  }

  /** `chip`: the question comes from a button and not from the box. */
  ask(event: AskEvent, chip = !!event.suggestion_id): void {
    // A starter, a follow-up or a question of the brief: its button leaves the screen, so the
    // focus goes to the box.
    if (chip) this.box?.box.nativeElement.focus();
    const scope = this.oneReport && this.reportId ? { document_id: this.reportId } : null;
    this.send({
      question: event.text,
      suggestion_id: event.suggestion_id,
      scope,
      // A question on one report reads that report only.
      ...(!scope && readsNotes(this.answerFrom)),
    });
  }

  /** The offer of a declined question on one report. */
  askAll(turn: ShownTurn): void {
    if (this.busy) return;
    this.oneReport = false;
    this.send({ question: turn.question });
  }

  /** The offer of a question that the notes do not answer. */
  askReports(turn: ShownTurn): void {
    if (this.busy) return;
    this.answerFrom = 'reports';
    this.send({
      question: turn.question,
      sources: 'reports',
      ...(turn.company_key && { company_key: turn.company_key }),
    });
  }

  /** The question of a failed turn, once more. */
  askAgain(turn: ShownTurn): void {
    this.send({
      question: turn.question,
      scope: turn.scope,
      ...(turn.company_key && { company_key: turn.company_key }),
      ...readsNotes(turn.evidence_from),
    });
  }

  /** The question of a stopped turn goes into the box, with its scope. */
  edit(turn: ShownTurn): void {
    if (!this.box) return;
    this.oneReport = !!turn.scope && turn.scope.document_id === this.reportId;
    this.answerFrom = turn.evidence_from ?? 'reports';
    this.box.text = turn.question ?? '';
    this.box.box.nativeElement.focus();
  }

  /** The company that the user chose for this turn, by the name that a clarification offered. */
  companyOf({ company_key }: ShownTurn): string {
    if (!company_key) return '';
    for (const { decline } of this.turns) {
      const option = decline?.offer?.options.find((item) => item.company_key === company_key);
      if (option) return option.label;
    }
    return '';
  }

  /** The company of a clarification that the user chose: that of a later turn. */
  chosenOf(turn: ShownTurn): string | null {
    const keys = turn.decline?.offer?.options.map(({ company_key }) => company_key);
    if (!keys?.length) return null;
    // The newest turn is the first: the next question after the clarification comes first here.
    const later = this.turns.slice(0, this.turns.indexOf(turn)).reverse();
    return later.find((item) => keys.includes(item.company_key ?? ''))?.company_key ?? null;
  }

  /**
   * The user stops the running turn. The blocks that came stay, and the turn says that it is
   * not complete. A question whose turn did not show yet goes back into the box.
   */
  stopRun(): void {
    if (!this.busy) return;
    this.run?.unsubscribe();
    if (this.waiting !== null && this.box) this.box.text ||= this.waiting;
    this.waiting = null;
    this.turns = this.turns.map((turn) =>
      turn.status === 'running' ? { ...turn, stopped: true } : turn,
    );
    // The Stop control leaves the screen: the focus goes to the box.
    this.box?.box.nativeElement.focus();
    this.refreshConversations();
  }

  chooseCompany(turn: ShownTurn, companyKey: string): void {
    this.send({
      question: turn.question,
      scope: turn.scope,
      company_key: companyKey,
      ...readsNotes(turn.evidence_from),
    });
  }

  newConversation(): void {
    this.clear();
    this.box?.box.nativeElement.focus();
  }

  open(conversationId: string): void {
    this.stop();
    this.retry = null;
    this.loading = true;
    this.opening = this.api
      .getConversation(conversationId)
      // It also ends when a question or another conversation takes its place.
      .pipe(finalize(() => (this.loading = false)))
      .subscribe({
        next: (conversation) => {
          const turns = rated(conversation);
          this.show(conversationId, [...turns].reverse());
          this.backToPlace();
          this.reportId = turns.at(-1)?.scope?.document_id ?? null;
          this.oneReport = !!this.reportId;
          this.answerFrom = turns.at(-1)?.evidence_from ?? 'reports';
          this.follow(turns.filter(({ status }) => status === 'running'));
        },
        error: ({ status }: HttpErrorResponse) => {
          // An address of another user, of a turn that left no record, or no identifier at all.
          if (status === 404 || status === 422) {
            this.clear();
            this.message = 'This conversation is not available.';
          } else {
            this.retryText = 'The conversation could not be loaded.';
            this.retry = () => this.open(conversationId);
          }
        },
      });
  }

  /** The user chose a turn, or a citation of it: the screen shows its sources and checks. */
  select(turn: ShownTurn, source?: Source | null): void {
    this.selectedId = turn.turn_id;
    this.activeSource = source?.no ?? null;
  }

  /** The text of a copy of this turn that the server did not take. */
  problemOf(turn: ShownTurn): string {
    return this.problem?.turn_id === turn.turn_id ? this.problem.text : '';
  }

  openReport(source: Source): void {
    // Back from the report shows this turn and this source again.
    history.replaceState({ ...history.state, place: { turn: this.selectedId, source: source.no } }, '');
    const note = source.kind === 'note';
    void this.router.navigate(note ? ['/notes', source.note_id] : ['/reports', source.document_id], {
      queryParams: note ? placeParams(source.place) : { page: source.page_from },
      state: { highlight: textToMark(source), back: this.router.url },
    });
  }

  sendFeedback(turn: ShownTurn, body: FeedbackRequest): void {
    this.problem = null;
    this.runner.rate(turn.turn_id, body).subscribe((change) => {
      const now = this.turns.find(({ turn_id }) => turn_id === turn.turn_id);
      if (now) this.replace({ ...now, ...change });
    });
  }

  recordCopy(turn: ShownTurn): void {
    this.problem = null;
    this.api.recordCopy(turn.turn_id).subscribe({
      error: () => this.tell(turn, COPY_PROBLEM),
    });
  }

  private send(request: Omit<TurnRequest, 'origin'>): void {
    if (this.busy || this.held || !request.question) return;
    this.opening?.unsubscribe();
    this.busy = true;
    this.waiting = request.question;
    this.message = '';
    this.problem = null;
    this.run = this.runner
      .run({ origin: 'ask', conversation_id: this.conversationId, ...request })
      .pipe(finalize(() => (this.busy = false)))
      .subscribe({
        next: (turn) => {
          this.waiting = null;
          if (this.turns.some(({ turn_id }) => turn_id === turn.turn_id)) {
            this.replace(turn);
          } else {
            this.turns = [turn, ...this.turns];
            this.keep(turn.conversation_id);
            this.selectedId = turn.turn_id;
            this.activeSource = null;
          }
        },
        error: (error: HttpErrorResponse) => {
          this.waiting = null;
          if (error.status === 429) {
            this.message = `Too many questions. Try again ${waitText(error)}.`;
            this.hold(Number(error.headers.get('Retry-After')));
          } else if (error.status === 0) {
            this.message = 'No connection to the server. Check the network, then ask again.';
          } else {
            this.message = 'The assistant cannot answer at the moment.';
          }
          // The question was not sent: keep it for the next try.
          if (this.box) this.box.text ||= request.question ?? '';
        },
        complete: () => this.refreshConversations(),
      });
  }

  /**
   * The turns of an opened conversation that still run at the server go on here. There can be
   * two: a stopped turn runs on, and the user can ask the next question.
   */
  private follow(running: Turn[]): void {
    if (!running.length) return;
    this.busy = true;
    this.run = merge(...running.map((turn) => this.runner.follow(turn)))
      .pipe(finalize(() => (this.busy = false)))
      .subscribe({
        next: (turn) => this.replace(turn),
        complete: () => this.refreshConversations(),
      });
  }

  private replace(turn: ShownTurn): void {
    this.turns = this.turns.map((old) => (old.turn_id === turn.turn_id ? turn : old));
  }

  /** The new conversation joins the list. The old list stays when this call fails. */
  private refreshConversations(): void {
    this.list.read().subscribe({
      next: (items) => (this.conversations = items),
      error: () => undefined,
    });
  }

  private show(conversationId: string | null, turns: ShownTurn[]): void {
    this.keep(conversationId);
    this.turns = turns;
    this.selectedId = turns[0]?.turn_id ?? null;
    this.activeSource = null;
    this.message = '';
    this.problem = null;
  }

  /** After Back from a report: the turn and the source that the user came from. */
  private backToPlace(): void {
    const place = (history.state as { place?: { turn?: string; source?: number } } | null)?.place;
    const turn = this.turns.find(({ turn_id }) => turn_id === place?.turn);
    if (!turn || !turn.sources.some(({ no }) => no === place?.source)) return;
    this.selectedId = turn.turn_id;
    this.activeSource = place?.source ?? null;
  }

  /** A copy failed: the text shows in the foot of its turn. */
  private tell(turn: ShownTurn, text: string): void {
    this.problem = { turn_id: turn.turn_id, text };
  }

  /** No question goes out for the time that the server named. */
  private hold(seconds: number): void {
    if (!(seconds > 0)) return;
    this.held = true;
    clearTimeout(this.holdTimer);
    this.holdTimer = setTimeout(() => {
      this.held = false;
      this.message = '';
    }, Math.ceil(seconds) * 1000);
  }

  private clear(): void {
    this.stop();
    this.retry = null;
    this.show(null, []);
    this.reportId = null;
    this.oneReport = false;
    this.answerFrom = 'reports';
  }

  /** Sets the open conversation, here and in the address. */
  private keep(conversationId: string | null): void {
    this.conversationId = conversationId;
    void this.router.navigate([], {
      relativeTo: this.route,
      queryParams: { conversation: conversationId },
      replaceUrl: true,
    });
  }

  private stop(): void {
    this.run?.unsubscribe();
    this.opening?.unsubscribe();
  }
}
