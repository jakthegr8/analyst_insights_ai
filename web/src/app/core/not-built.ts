import { Observable, throwError } from 'rxjs';

/** The reply of a stub: an error that names the session that builds the part. */
export function notBuilt<T>(session: string, part: string): Observable<T> {
  return throwError(() => new Error(`Not built: session ${session} builds ${part}.`));
}
