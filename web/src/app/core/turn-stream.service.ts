import { inject, Injectable } from '@angular/core';
import { Observable } from 'rxjs';

import { ApiService } from './api.service';
import { StreamEvent, StreamEventName } from './api.types';

const EVENTS: StreamEventName[] = [
  'status',
  'source_line',
  'source',
  'block',
  'decline',
  'suggestions',
  'done',
  'failed',
];
const TRIES = 3;
const RETRY_MS = 2000;

/**
 * The events of a turn as an observable (docs/specs/09-web-ui.md, "Shared parts").
 *
 * Completes after `done` or `failed`. A lost connection is opened again and goes on after the
 * last event. Errors after 3 tries in a row that bring no event.
 */
@Injectable({ providedIn: 'root' })
export class TurnStreamService {
  private readonly api = inject(ApiService);

  open(turnId: string): Observable<StreamEvent> {
    return new Observable((subscriber) => {
      let source: EventSource;
      let timer: ReturnType<typeof setTimeout> | undefined;
      let lastId = 0;
      let failures = 0;

      const connect = () => {
        source = new EventSource(this.api.streamTurn(turnId));
        for (const name of EVENTS) {
          source.addEventListener(name, (message: MessageEvent<string>) => {
            failures = 0;
            // A new event source cannot send `Last-Event-ID`: the server starts from 1 again.
            const id = Number(message.lastEventId);
            // The last event always passes: for a turn that the server no longer holds, or that
            // shows as a decline now, the stream is a lone `done` with the identifier 1.
            const last = name === 'done' || name === 'failed';
            if (id && id <= lastId && !last) return;
            lastId = id || lastId;
            subscriber.next({ event: name, data: JSON.parse(message.data) } as StreamEvent);
            if (last) subscriber.complete();
          });
        }
        source.addEventListener('error', () => {
          failures += 1;
          if (failures >= TRIES) {
            source.close();
            // An event source hides the status of a refusal. This call shows a 401 to the
            // interceptor, so that an ended session leads to the sign-in screen.
            this.api.getTurn(turnId).subscribe({ error: () => undefined });
            subscriber.error(new Error('The event stream cannot be opened.'));
          } else if (source.readyState === EventSource.CLOSED) {
            // The browser reconnects by itself, with the last event identifier, after a lost
            // connection. It gives up after a reply that is not 200.
            timer = setTimeout(connect, RETRY_MS);
          }
        });
      };
      connect();

      return () => {
        clearTimeout(timer);
        source.close();
      };
    });
  }
}
