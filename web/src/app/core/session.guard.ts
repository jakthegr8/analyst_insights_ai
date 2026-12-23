import { CanActivateFn } from '@angular/router';

/**
 * The guard of every screen but sign-in (docs/specs/09-web-ui.md, "A screen needs a session").
 *
 * Stub: lets every route through. Session S7 builds it: load the session, and without one
 * route to `#/sign-in` and keep the wanted route.
 */
export const sessionGuard: CanActivateFn = () => true;
