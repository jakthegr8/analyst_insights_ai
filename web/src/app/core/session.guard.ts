import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { catchError, map, of } from 'rxjs';

import { SessionState } from './api.types';
import { SessionService } from './session.service';

/**
 * The guard of every screen but sign-in (docs/specs/09-web-ui.md, "A screen needs a session").
 * Without a session, or with a temporary password, it routes to `#/sign-in` and keeps the
 * wanted route. When the session cannot be read, the shell covers the screen with "Try again".
 */
export const sessionGuard: CanActivateFn = (_route, wanted) => {
  const session = inject(SessionService);
  const router = inject(Router);
  const check = (state: SessionState | null) =>
    (state && !state.must_change_password) ||
    router.createUrlTree(['/sign-in'], { queryParams: { next: wanted.url } });

  return session.state
    ? check(session.state)
    : session.load().pipe(
        map(check),
        catchError(() => of(true)),
      );
};
