import { Injectable } from '@angular/core';
import { BehaviorSubject, Observable } from 'rxjs';

import { SessionState } from './api.types';
import { notBuilt } from './not-built';

/**
 * Who is signed in (docs/specs/09-web-ui.md, "Shared parts").
 *
 * Stub with the final signatures: nobody is signed in. Session S7 builds it: load the
 * session at start, sign in and out, and hold `report_count`.
 */
@Injectable({ providedIn: 'root' })
export class SessionService {
  private readonly current = new BehaviorSubject<SessionState | null>(null);

  /** The session state, and every change of it. `null`: nobody is signed in. */
  readonly state$: Observable<SessionState | null> = this.current.asObservable();

  get state(): SessionState | null {
    return this.current.value;
  }

  /** The number of reports that the user may read: the count of the scope control. */
  get reportCount(): number | null {
    return this.current.value?.report_count ?? null;
  }

  /** Reads the session from the server. Gives `null` when nobody is signed in. */
  load(): Observable<SessionState | null> {
    return notBuilt('S7', 'SessionService.load');
  }

  signIn(signInName: string, password: string): Observable<SessionState> {
    void [signInName, password];
    return notBuilt('S7', 'SessionService.signIn');
  }

  changePassword(currentPassword: string, newPassword: string): Observable<void> {
    void [currentPassword, newPassword];
    return notBuilt('S7', 'SessionService.changePassword');
  }

  signOut(): Observable<void> {
    return notBuilt('S7', 'SessionService.signOut');
  }
}
