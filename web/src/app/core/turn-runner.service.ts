import { inject, Injectable } from '@angular/core';
import { catchError, concat, finalize, map, Observable, of, scan, Subject, switchMap } from 'rxjs';

import { ApiService } from './api.service';
import { Conversation, FeedbackRequest, StreamEvent, Turn, TurnRequest } from './api.types';
import { SuggestionsService } from './suggestions.service';
import { TurnStreamService } from './turn-stream.service';

export type TurnStep = Extract<StreamEvent, { event: 'status' }>['data']['step'];

/** A turn as a screen shows it. While it runs, `step` is the step of the latest `status` event. */
export type ShownTurn = Turn & {
  step?: TurnStep;
  /** The user stopped the turn on this screen. Its last blocks are not shown. */
  stopped?: boolean;
  /** The stream was lost, so the turn failed on this screen. The server can still end it. */
  lost?: boolean;
  /** The rating that the server holds. */
  rating?: 'up' | 'down' | null;
  /** What became of the last feedback. */
  feedback?: 'sent' | 'failed';
};

/**
 * Sends a turn and folds the events of its stream into the turn. Every screen with a question
 * box uses it.
 */
@Injectable({ providedIn: 'root' })
export class TurnRunnerService {
  private readonly api = inject(ApiService);
  private readonly stream = inject(TurnStreamService);
  private readonly suggestions = inject(SuggestionsService);

  /** The number of accepted turns that run now. The mark of the chat view turns meanwhile. */
  running = 0;
  /** Emits when an accepted turn ended, or when its screen stopped it. */
  readonly ended = new Subject<void>();

  /**
   * Gives the turn when it is accepted and again after each event, and completes when it ends.
   * A stream that fails ends with the status `failed`. The observable errors only when
   * `createTurn` is refused, with its `HttpErrorResponse`.
   */
  run(request: TurnRequest): Observable<ShownTurn> {
    // With the suggestions off, the server makes no call for them and the turn ends sooner.
    const body = this.suggestions.on ? request : { ...request, suggestions: false };
    return this.api.createTurn(body).pipe(
      switchMap((accepted) => {
        const started: ShownTurn = {
          ...accepted,
          created_at: new Date().toISOString(),
          origin: request.origin,
          question: request.question ?? null,
          action: request.action ?? null,
          scope: request.scope ?? null,
          status: 'running',
          path: null,
          label: 'AI-generated summary, not a research report. Verify against the source.',
          source_line: null,
          blocks: [],
          sources: [],
          facts: [],
          decline: null,
          checks: null,
          suggestions: [],
          record_saved_at: null,
          company_key: request.company_key ?? null,
          ...(request.sources && { evidence_from: request.sources }),
        };
        return this.follow(started);
      }),
    );
  }

  /**
   * Gives a turn that runs at the server, and the turn again after each event, and completes
   * when it ends. A screen that read the turn late follows it with this. The stream starts at
   * the first event again, so the blocks and the sources of the turn are built from it anew.
   */
  follow(turn: Turn): Observable<ShownTurn> {
    const started: ShownTurn = { ...turn, blocks: [], sources: [] };
    const events = this.stream.open(turn.turn_id).pipe(catchError(() => of('lost' as const)));
    const apply = (shown: ShownTurn, event: StreamEvent | 'lost'): ShownTurn =>
      event === 'lost' ? { ...shown, status: 'failed', lost: true } : applyEvent(shown, event);
    this.running += 1;
    return concat(of(started), events.pipe(scan(apply, started))).pipe(
      finalize(() => {
        this.running -= 1;
        this.ended.next();
      }),
    );
  }

  /** Sends a feedback, and gives what the turn then shows of it. It does not error. */
  rate(turnId: string, body: FeedbackRequest): Observable<Pick<ShownTurn, 'rating' | 'feedback'>> {
    return this.api.sendFeedback(turnId, body).pipe(
      map(() => ({
        rating: body.rating === 'none' ? null : body.rating,
        feedback: 'sent' as const,
      })),
      catchError(() => of({ feedback: 'failed' as const })),
    );
  }
}

/** The turns of a conversation, each with the rating that the server holds of it. */
export function rated({ turns, ratings }: Pick<Conversation, 'turns' | 'ratings'>): ShownTurn[] {
  return turns.map((turn) => {
    const rating = ratings?.[turn.turn_id];
    return rating ? { ...turn, rating } : turn;
  });
}

/** The turn after one event of its stream. */
export function applyEvent(turn: ShownTurn, event: StreamEvent): ShownTurn {
  switch (event.event) {
    case 'status':
      return { ...turn, step: event.data.step };
    case 'source_line':
      return { ...turn, source_line: event.data.text };
    case 'source':
      return { ...turn, sources: [...turn.sources, event.data] };
    case 'block':
      return { ...turn, blocks: [...turn.blocks, event.data] };
    case 'decline':
      return { ...turn, decline: event.data };
    case 'suggestions':
      return { ...turn, suggestions: event.data.items };
    case 'done':
      return event.data;
    case 'failed':
      return { ...turn, status: 'failed' };
  }
}
