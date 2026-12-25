import { inject, Injectable } from '@angular/core';
import { catchError, concat, finalize, Observable, of, scan, Subject, switchMap } from 'rxjs';

import { ApiService } from './api.service';
import { StreamEvent, Turn, TurnRequest } from './api.types';
import { SuggestionsService } from './suggestions.service';
import { TurnStreamService } from './turn-stream.service';

export type TurnStep = Extract<StreamEvent, { event: 'status' }>['data']['step'];

/** A turn as a screen shows it. While it runs, `step` is the step of the latest `status` event. */
/** `stopped`: the user stopped the turn on this screen. Its last blocks are not shown. */
export type ShownTurn = Turn & { step?: TurnStep; stopped?: boolean };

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
    const failed: StreamEvent = {
      event: 'failed',
      data: { error: { code: 'service_problem', message: '' } },
    };
    const events = this.stream.open(turn.turn_id).pipe(catchError(() => of(failed)));
    this.running += 1;
    return concat(of(started), events.pipe(scan(applyEvent, started))).pipe(
      finalize(() => {
        this.running -= 1;
        this.ended.next();
      }),
    );
  }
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
