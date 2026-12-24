import { HttpErrorResponse } from '@angular/common/http';
import { DestroyRef, inject } from '@angular/core';
import { ActivatedRoute, Router } from '@angular/router';
import { NgxUiLoaderService } from 'ngx-ui-loader';
import { finalize, forkJoin, Subscription } from 'rxjs';

import { ApiService } from '../../core/api.service';
import {
  ConversationSummary,
  FeedbackRequest,
  Source,
  Suggestion,
  TurnRequest,
} from '../../core/api.types';
import { ConversationListService } from '../../core/conversation-list.service';
import { ShownTurn, TurnRunnerService } from '../../core/turn-runner.service';
import { waitText } from '../../core/wait-text';
import { AskBoxComponent, AskEvent } from './ask-box.component';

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

  busy = false;
  /** An earlier conversation is on its way from the server. */
  loading = false;
  message = '';
  /** Set when a read call failed: what "Try again" does. */
  retry: (() => void) | null = null;

  private box?: AskBoxComponent;
  private run?: Subscription;
  private opening?: Subscription;
  private address?: Subscription;

  constructor() {
    inject(DestroyRef).onDestroy(() => {
      this.address?.unsubscribe();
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
    const { question, ...rest } = history.state ?? {};
    if (typeof question === 'string') {
      history.replaceState(rest, '');
      this.send({ question });
    }
  }

  load(): void {
    this.retry = null;
    this.loader.start('ask');
    forkJoin([this.api.listStarters({ screen: 'ask' }), this.list.read()])
      .pipe(finalize(() => this.loader.stop('ask')))
      .subscribe({
        next: ([starters, conversations]) => {
          this.starters = starters.items;
          this.conversations = conversations;
        },
        error: () => (this.retry = () => this.load()),
      });
  }

  ask(event: AskEvent): void {
    this.send({
      question: event.text,
      suggestion_id: event.suggestion_id,
      scope: this.oneReport && this.reportId ? { document_id: this.reportId } : null,
    });
  }

  /** The offer of a declined question on one report. */
  askAll(turn: ShownTurn): void {
    if (this.busy) return;
    this.oneReport = false;
    this.send({ question: turn.question });
  }

  chooseCompany(turn: ShownTurn, companyKey: string): void {
    this.send({ question: turn.question, scope: turn.scope, company_key: companyKey });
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
        next: ({ turns }) => {
          this.show(conversationId, [...turns].reverse());
          this.reportId = turns.at(-1)?.scope?.document_id ?? null;
          this.oneReport = !!this.reportId;
        },
        error: ({ status }: HttpErrorResponse) => {
          // An address of another user, of a turn with no record, or no identifier at all.
          if (status === 404 || status === 422) {
            this.clear();
            this.message = 'This conversation is not available.';
          } else {
            this.retry = () => this.open(conversationId);
          }
        },
      });
  }

  /** The user chose a turn, or a citation of it: the screen shows its sources and checks. */
  select(turn: ShownTurn, source?: Source): void {
    this.selectedId = turn.turn_id;
    this.activeSource = source?.no ?? null;
  }

  openReport(source: Source): void {
    void this.router.navigate(['/reports', source.document_id], {
      queryParams: { page: source.page_from },
      state: { highlight: source.quote },
    });
  }

  sendFeedback(turn: ShownTurn, body: FeedbackRequest): void {
    this.message = '';
    this.api.sendFeedback(turn.turn_id, body).subscribe({
      error: () => (this.message = 'The feedback was not saved. Try again.'),
    });
  }

  recordCopy(turn: ShownTurn): void {
    this.message = '';
    this.api.recordCopy(turn.turn_id).subscribe({
      error: () => (this.message = 'The copy was not saved to the record. Copy the answer again.'),
    });
  }

  private send(request: Omit<TurnRequest, 'origin'>): void {
    if (this.busy || !request.question) return;
    this.opening?.unsubscribe();
    this.busy = true;
    this.message = '';
    this.run = this.runner
      .run({ origin: 'ask', conversation_id: this.conversationId, ...request })
      .pipe(finalize(() => (this.busy = false)))
      .subscribe({
        next: (turn) => {
          if (this.turns.some(({ turn_id }) => turn_id === turn.turn_id)) {
            this.turns = this.turns.map((old) => (old.turn_id === turn.turn_id ? turn : old));
          } else {
            this.turns = [turn, ...this.turns];
            this.keep(turn.conversation_id);
            this.selectedId = turn.turn_id;
            this.activeSource = null;
          }
        },
        error: (error: HttpErrorResponse) => {
          this.message =
            error.status === 429
              ? `Too many questions. Try again ${waitText(error)}.`
              : 'The assistant cannot answer at the moment.';
          // The question was not sent: keep it for the next try.
          if (this.box) this.box.text ||= request.question ?? '';
        },
        complete: () => this.refreshConversations(),
      });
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
  }

  private clear(): void {
    this.stop();
    this.retry = null;
    this.show(null, []);
    this.reportId = null;
    this.oneReport = false;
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
