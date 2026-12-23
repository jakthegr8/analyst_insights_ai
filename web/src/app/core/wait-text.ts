import { HttpErrorResponse } from '@angular/common/http';

/**
 * How long to wait after a 429 reply, from its header `Retry-After`: "in 45 seconds",
 * "in 5 minutes", "in 3 hours", or "later" when the reply does not say.
 */
export function waitText(error: HttpErrorResponse): string {
  const seconds = Math.ceil(Number(error.headers.get('Retry-After')));
  if (!(seconds > 0)) return 'later';
  if (seconds < 120) return seconds === 1 ? 'in 1 second' : `in ${seconds} seconds`;
  if (seconds < 7200) return `in ${Math.ceil(seconds / 60)} minutes`;
  return `in ${Math.ceil(seconds / 3600)} hours`;
}
