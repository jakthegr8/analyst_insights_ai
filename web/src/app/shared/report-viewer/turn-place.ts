import { HttpErrorResponse } from '@angular/common/http';
import { DestroyRef, inject } from '@angular/core';
import { EMPTY, merge, Observable, of, Subscription, switchMap, tap } from 'rxjs';

import { ApiService } from '../../core/api.service';
import { FeedbackRequest, Turn, TurnRequest } from '../../core/api.types';
import { rated, ShownTurn, TurnRunnerService } from '../../core/turn-runner.service';
import { waitText } from '../../core/wait-text';

/**
 * A place of a screen that shows one turn, or with `keeps` the turns of one conversation. Make it
 * in a field of a component: it stops when the component is destroyed.
 */
export class TurnPlace {
  private readonly runner = inject(TurnRunnerService);
  private readonly api = inject(ApiService);

  /** The turns that are shown, newest first. */
  turns: ShownTurn[] = [];
  busy = false;
  /** The text for a turn that the server did not take. `aia-turn` shows a turn that failed. */
  refused = '';
  /** The question that the server did not take. The question box shows it again. */
  returned = '';
  /** The conversation of the last turn, for the questions that follow it. */
  conversationId: string | null = null;
  /** The last turn that the user asked for in this place: the view goes to it. */
  askedId: string | null = null;
  /** The turns of an earlier conversation are on their way. */
  loading = false;
  /** They could not be read. */
  loadFailed = false;

  /** A question that came before the earlier turns did. It goes out after them. */
  private waiting: TurnRequest | null = null;
  private running = Subscription.EMPTY;

  /** `keeps`: a new turn shows above those before it, and not in their place. */
  constructor(private readonly keeps = false) {
    inject(DestroyRef).onDestroy(() => this.running.unsubscribe());
  }

  /** The newest turn. */
  get turn(): ShownTurn | null {
    return this.turns[0] ?? null;
  }

  start(request: TurnRequest): void {
    if (this.keeps && this.busy) return; // the running turn stays, and goes on to its end
    if (this.loading) {
      this.waiting = request;
      this.busy = true;
      return;
    }
    this.running.unsubscribe();
    if (!this.keeps) this.turns = [];
    this.refused = this.returned = '';
    this.loadFailed = false;
    this.busy = true;
    this.running = this.runner.run(request).subscribe({
      next: (turn) => {
        this.askedId = turn.turn_id;
        this.put(turn);
      },
      error: (error: HttpErrorResponse) => {
        this.busy = false;
        this.returned = request.question ?? '';
        this.refused =
          error.status === 429
            ? `Too many questions. Try again ${waitText(error)}.`
            : 'The assistant cannot answer at the moment.';
      },
      complete: () => (this.busy = false),
    });
  }

  /**
   * Shows a turn that the user sent before, as the server gives it now: the server screens a
   * turn again at every read. A turn that still runs is followed to its end. A turn that is
   * gone, or that cannot be read, leaves the place empty. `read` gets the turn when it is here.
   * `gone` is called when the server no longer gives the turn (404).
   */
  show(turnId: string, read: (turn: Turn) => void, gone: () => void = () => undefined): void {
    this.clear();
    this.busy = true;
    this.running = this.api
      .getTurn(turnId)
      .pipe(
        tap(read),
        switchMap((turn) => (turn.status === 'running' ? this.runner.follow(turn) : of(turn))),
      )
      .subscribe({
        next: (turn) => this.put(turn),
        error: (error: HttpErrorResponse) => {
          this.clear();
          // 404: the server no longer gives the turn. After another failure it may still be there.
          if (error.status === 404) gone();
        },
        complete: () => (this.busy = false),
      });
  }

  /**
   * Shows the questions of a conversation that the user had before, as the server gives them now.
   * `found` gives the identifier of the conversation, or `null` when there is none.
   */
  open(found: Observable<string | null>): void {
    this.clear();
    this.loading = true;
    this.running = found
      .pipe(
        switchMap((id) => (id ? this.api.getConversation(id) : EMPTY)),
        switchMap((conversation) => {
          this.conversationId = conversation.conversation_id;
          this.turns = rated(conversation)
            .filter(({ question }) => question) // no summary
            .reverse();
          this.loading = false;
          const running = this.turns.filter(({ status }) => status === 'running');
          this.busy ||= running.length > 0;
          return merge(...running.map((turn) => this.runner.follow(turn)));
        }),
      )
      .subscribe({
        next: (turn) => this.put(turn),
        error: (error: HttpErrorResponse) => {
          this.loadFailed = error.status !== 404; // 404: the user deleted it in between
          this.opened();
        },
        complete: () => this.opened(),
      });
  }

  private opened(): void {
    this.loading = this.busy = false;
    const next = this.waiting;
    this.waiting = null;
    if (next) this.start({ ...next, conversation_id: this.conversationId });
  }

  /** The user stops the running answer. What came of it stays, and the turn says so. */
  stop(): void {
    this.running.unsubscribe();
    this.busy = false;
    this.turns = this.turns.map((turn) =>
      turn.status === 'running' ? { ...turn, stopped: true } : turn,
    );
  }

  /** Sends the question of a failed turn again, or of a turn for the company that the user chose. */
  askAgain(turn: ShownTurn, companyKey: string | null = turn.company_key ?? null): void {
    this.start({
      origin: turn.origin,
      question: turn.question,
      scope: turn.scope,
      company_key: companyKey,
      conversation_id: this.conversationId,
    });
  }

  clear(): void {
    this.running.unsubscribe();
    this.turns = [];
    this.busy = this.loading = this.loadFailed = false;
    this.refused = this.returned = '';
    this.conversationId = this.askedId = this.waiting = null;
  }

  feedback(body: FeedbackRequest, turn = this.turn): void {
    if (!turn) return;
    this.runner.rate(turn.turn_id, body).subscribe((change) => {
      this.turns = this.turns.map((old) =>
        old.turn_id === turn.turn_id ? { ...old, ...change } : old,
      );
    });
  }

  copied(turn = this.turn): void {
    if (turn) this.api.recordCopy(turn.turn_id).subscribe({ error: () => null });
  }

  /** A turn that is here already takes its next state. Another one is the newest. */
  private put(turn: ShownTurn): void {
    this.conversationId = turn.conversation_id;
    this.turns = this.turns.some(({ turn_id }) => turn_id === turn.turn_id)
      ? this.turns.map((old) => (old.turn_id === turn.turn_id ? turn : old))
      : [turn, ...this.turns];
  }
}
