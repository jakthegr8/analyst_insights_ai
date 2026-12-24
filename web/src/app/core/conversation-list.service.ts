import { inject, Injectable } from '@angular/core';
import { filter, finalize, map, Observable, share, takeUntil } from 'rxjs';

import { ApiService } from './api.service';
import { ConversationSummary } from './api.types';
import { SessionService } from './session.service';

/**
 * The list of the user's conversations, newest first. The ask screen reads it, and the side bar
 * of the chat view shows it on every screen.
 */
@Injectable({ providedIn: 'root' })
export class ConversationListService {
  private readonly api = inject(ApiService);
  private readonly signedOut = inject(SessionService).state$.pipe(filter((state) => !state));

  /** The list of the last read. `null`: not read yet for the user who is signed in. */
  items: ConversationSummary[] | null = null;

  private reading?: Observable<ConversationSummary[]>;

  /** A read has not ended. */
  get busy(): boolean {
    return !!this.reading;
  }

  constructor() {
    // The next user of this browser must not see the titles of this one.
    this.signedOut.subscribe(() => (this.items = null));
  }

  /** Reads the list from the server. Two readers at the same time share one call. */
  read(): Observable<ConversationSummary[]> {
    return (this.reading ??= this.api.listConversations().pipe(
      takeUntil(this.signedOut),
      map(({ items }) => (this.items = items)),
      finalize(() => (this.reading = undefined)),
      share(),
    ));
  }
}
