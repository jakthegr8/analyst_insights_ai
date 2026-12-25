import { HttpErrorResponse } from '@angular/common/http';
import { DestroyRef, inject } from '@angular/core';
import { of, Subscription, switchMap, tap } from 'rxjs';

import { ApiService } from '../../core/api.service';
import { FeedbackRequest, Turn, TurnRequest } from '../../core/api.types';
import { ShownTurn, TurnRunnerService } from '../../core/turn-runner.service';
import { waitText } from '../../core/wait-text';

/**
 * A place of a screen that shows one turn at a time. Make it in a field of a component: it
 * stops when the component is destroyed.
 */
export class TurnPlace {
  private readonly runner = inject(TurnRunnerService);
  private readonly api = inject(ApiService);

  turn: ShownTurn | null = null;
  busy = false;
  /** The text for a turn that the server did not take. `aia-turn` shows a turn that failed. */
  refused = '';
  /** The conversation of the last turn, for the questions that follow it. */
  conversationId: string | null = null;

  private request: TurnRequest | null = null;
  private running = Subscription.EMPTY;

  constructor() {
    inject(DestroyRef).onDestroy(() => this.running.unsubscribe());
  }

  start(request: TurnRequest): void {
    this.running.unsubscribe();
    this.request = request;
    this.turn = null;
    this.refused = '';
    this.busy = true;
    this.running = this.runner.run(request).subscribe({
      next: (turn) => {
        this.turn = turn;
        this.conversationId = turn.conversation_id;
      },
      error: (error: HttpErrorResponse) => {
        this.busy = false;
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
        next: (turn) => {
          this.turn = turn;
          this.conversationId = turn.conversation_id;
        },
        error: (error: HttpErrorResponse) => {
          this.clear();
          // 404: the server no longer gives the turn. After another failure it may still be there.
          if (error.status === 404) gone();
        },
        complete: () => (this.busy = false),
      });
  }

  /** Sends the question again for the company that the user chose. */
  choose(companyKey: string): void {
    if (!this.request) return;
    this.start({
      ...this.request,
      company_key: companyKey,
      conversation_id: this.conversationId,
    });
  }

  clear(): void {
    this.running.unsubscribe();
    this.turn = null;
    this.busy = false;
    this.refused = '';
    this.conversationId = null;
  }

  feedback(body: FeedbackRequest): void {
    // A rating that is not stored changes nothing on the screen.
    if (this.turn) this.api.sendFeedback(this.turn.turn_id, body).subscribe({ error: () => null });
  }

  copied(): void {
    if (this.turn) this.api.recordCopy(this.turn.turn_id).subscribe({ error: () => null });
  }
}
