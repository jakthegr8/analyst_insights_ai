import { Injectable } from '@angular/core';
import { Observable } from 'rxjs';

import { StreamEvent } from './api.types';
import { notBuilt } from './not-built';

/**
 * The events of a turn as an observable (docs/specs/09-web-ui.md, "Shared parts").
 *
 * Stub with the final signature. Session S7 builds it: open an `EventSource` on
 * `ApiService.streamTurn`, parse each event, complete on `done` or `failed`, and reconnect
 * with the last event identifier when the connection is lost.
 */
@Injectable({ providedIn: 'root' })
export class TurnStreamService {
  open(turnId: string): Observable<StreamEvent> {
    void turnId;
    return notBuilt('S7', 'TurnStreamService.open');
  }
}
