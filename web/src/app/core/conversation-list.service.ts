import { HttpErrorResponse } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import {
  catchError,
  filter,
  finalize,
  map,
  Observable,
  of,
  share,
  Subject,
  takeUntil,
  tap,
  throwError,
} from 'rxjs';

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

  /** The conversation that the user deleted, after the server took it. */
  readonly deleted = new Subject<string>();

  /**
   * The conversation that a report showed when the user left it. The list does not hold one whose
   * first answer still runs.
   */
  private readonly left = new Map<string, string>();

  private reading?: Observable<ConversationSummary[]>;

  /** A read has not ended. */
  get busy(): boolean {
    return !!this.reading;
  }

  constructor() {
    // The next user of this browser must not see the titles of this one.
    this.signedOut.subscribe(() => {
      this.items = null;
      this.left.clear();
    });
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

  /** The newest conversation with a question on this report. `null`: there is none. */
  ofReport(documentId: string): Observable<string | null> {
    return this.read().pipe(
      map(
        (items) =>
          items.find((item) => item.document_id === documentId)?.conversation_id ??
          this.left.get(documentId) ??
          null,
      ),
    );
  }

  leaveReport(documentId: string, conversationId: string): void {
    this.left.set(documentId, conversationId);
  }

  delete(conversationId: string): Observable<void> {
    return this.api.deleteConversation(conversationId).pipe(
      // 404: it was deleted already, in another tab.
      catchError((error: HttpErrorResponse) =>
        error.status === 404 ? of(undefined) : throwError(() => error),
      ),
      tap(() => {
        this.items = this.items?.filter((item) => item.conversation_id !== conversationId) ?? null;
        this.deleted.next(conversationId);
      }),
    );
  }
}
