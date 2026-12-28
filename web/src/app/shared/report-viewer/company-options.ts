import { catchError, debounceTime, map, Observable, of, switchMap } from 'rxjs';

import { ApiService } from '../../core/api.service';
import { CompanyOption } from '../../core/api.types';

/**
 * The companies for what the user types in a type-ahead, from the second character on.
 * `null`: there is nothing to say about the text (too short, or the call failed).
 * `withReports`: only the companies that have a report for the user.
 */
export function companyOptions(
  api: ApiService,
  typed: Observable<string>,
  withReports?: true,
): Observable<CompanyOption[] | null> {
  return typed.pipe(
    debounceTime(200),
    switchMap((text) => {
      const q = text.trim();
      if (q.length < 2) return of(null);
      return api.searchCompanies(q, withReports).pipe(
        map((reply) => reply.items),
        catchError(() => of(null)),
      );
    }),
  );
}

/** What the field shows for the company that is chosen. */
export function companyName(company: CompanyOption | null): string {
  return company?.name ?? '';
}
