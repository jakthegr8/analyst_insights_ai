import { HttpErrorResponse } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { Router } from '@angular/router';
import { BehaviorSubject, catchError, map, Observable, of, tap, throwError } from 'rxjs';

import { ApiService } from './api.service';
import { SessionState } from './api.types';

/** Who is signed in (docs/specs/09-web-ui.md, "Shared parts"). */
@Injectable({ providedIn: 'root' })
export class SessionService {
  private readonly api = inject(ApiService);
  private readonly router = inject(Router);
  private readonly current = new BehaviorSubject<SessionState | null>(null);

  /** The session state, and every change of it. `null`: nobody is signed in. */
  readonly state$: Observable<SessionState | null> = this.current.asObservable();

  /** The last session ended during use. The sign-in screen says so. */
  ended = false;

  /** The session could not be read, so nobody knows whether there is one. The shell says so. */
  failed = false;

  get state(): SessionState | null {
    return this.current.value;
  }

  /** The number of reports that the user may read: the count of the scope control. */
  get reportCount(): number | null {
    return this.current.value?.report_count ?? null;
  }

  /** What the user may do with private notes: keep own ones, read the samples, or nothing. */
  get notes(): 'own' | 'samples' | 'off' {
    return this.current.value?.user.notes ?? 'off';
  }

  /** "Good morning, Analyst A", by the clock of the user's own time zone. */
  get greeting(): string {
    const name = this.current.value?.user.display_name;
    if (!name) return '';
    const hour = new Date().getHours();
    // After midnight it is still "Good evening": "Good night" says goodbye.
    const part = hour < 5 || hour >= 17 ? 'evening' : hour < 12 ? 'morning' : 'afternoon';
    return `Good ${part}, ${name}`;
  }

  /** Reads the session from the server. Gives `null` when nobody is signed in. */
  load(): Observable<SessionState | null> {
    return this.api.getSession().pipe(
      catchError((error: HttpErrorResponse) => {
        this.failed = error.status !== 401;
        return this.failed ? throwError(() => error) : of(null);
      }),
      tap((state) => this.set(state)),
    );
  }

  signIn(signInName: string, password: string): Observable<SessionState> {
    return this.api
      .signIn({ sign_in_name: signInName, password })
      .pipe(tap((state) => this.set(state)));
  }

  changePassword(currentPassword: string, newPassword: string): Observable<void> {
    return this.api
      .changePassword({ current_password: currentPassword, new_password: newPassword })
      .pipe(tap(() => this.state && this.set({ ...this.state, must_change_password: false })));
  }

  signOut(): Observable<void> {
    return this.api.signOut().pipe(
      // 401: the session had ended already.
      catchError((error: HttpErrorResponse) =>
        error.status === 401 ? of(undefined) : throwError(() => error),
      ),
      map(() => this.current.next(null)),
    );
  }

  /** A call replied 401: forget the session, and sign in again before the same screen opens. */
  end(): void {
    this.ended = true; // first: who hears of the change can ask why
    this.current.next(null);
    if (!this.router.url.startsWith('/sign-in')) {
      void this.router.navigate(['/sign-in'], { queryParams: { next: this.router.url } });
    }
  }

  private set(state: SessionState | null): void {
    this.failed = false;
    if (state) this.ended = false;
    this.current.next(state);
  }
}
