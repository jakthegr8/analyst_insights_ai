import {
  HttpErrorResponse,
  HttpEvent,
  HttpHandler,
  HttpInterceptor,
  HttpRequest,
  HttpResponse,
} from '@angular/common/http';
import { Injectable } from '@angular/core';
import { catchError, from, Observable, switchMap } from 'rxjs';

/**
 * Replies that are asked for before the screen asks (docs/specs/09-web-ui.md, "The first data of a
 * screen is asked for early"). A wait is mostly the way to the server and back, so what the next
 * screen reads leaves while the user still points at its link.
 */
const started = new Map<string, { at: number; reply: Promise<Response> }>();

/** An older reply is not used: a report can be withdrawn or restricted in between. */
const KEPT_MS = 10_000;
/** A pointer that only crosses a link asks for nothing. */
const REST_MS = 80;

/** What each screen of the menu reads first, as `ApiService` writes the addresses. */
const FIRST_DATA: Record<string, string[]> = {
  '/chat': ['/api/conversations', '/api/starters?screen=ask', '/api/brief'],
  '/reports': ['/api/reports/facets', '/api/reports?page=1&page_size=20'],
  '/coverage': ['/api/coverage', '/api/my-list', '/api/starters?screen=coverage'],
  '/results': ['/api/results'],
  '/notes': ['/api/notes', '/api/models', '/api/drafts'],
};

/** The first data of the screen of an address such as `#/reports/RPT000124?page=2`. */
export function firstData(hash: string): string[] {
  const [path, query] = hash.replace(/^#/, '').split('?');
  // The choices in the address of a list change what it asks for.
  if (path in FIRST_DATA) return query ? [] : FIRST_DATA[path];
  const one = /^\/(reports|results)\/([A-Za-z0-9_-]+)$/.exec(path);
  return one ? [`/api/${one[1]}/${one[2]}`] : [];
}

export function askAhead(addresses: string[]): void {
  for (const address of addresses) {
    const before = started.get(address);
    if (before && performance.now() - before.at < KEPT_MS) continue;
    const reply = fetch(address, { headers: { Accept: 'application/json' } });
    reply.catch(() => undefined); // the screen asks again by itself
    started.set(address, { at: performance.now(), reply });
  }
}

/** Called once, before the application starts. */
export function startAhead(): void {
  if (!location.hash.startsWith('#/sign-in')) {
    askAhead(['/api/session', ...firstData(location.hash)]);
  }
  let rest: ReturnType<typeof setTimeout> | undefined;
  document.addEventListener('pointerover', (event) => {
    clearTimeout(rest);
    const href = (event.target as Element).closest('a[href^="#/"]')?.getAttribute('href');
    if (href && href !== location.hash) rest = setTimeout(() => askAhead(firstData(href)), REST_MS);
  });
  // The screen asks by itself now.
  document.addEventListener('click', () => clearTimeout(rest), true);
}

/** Gives a call of `HttpClient` the reply that is on its way already. Each is used once. */
@Injectable()
export class AheadInterceptor implements HttpInterceptor {
  intercept(request: HttpRequest<unknown>, next: HttpHandler): Observable<HttpEvent<unknown>> {
    if (request.method !== 'GET') {
      started.clear(); // the call can change what the replies hold, or who is signed in
      return next.handle(request);
    }
    const found = started.get(request.urlWithParams);
    started.delete(request.urlWithParams);
    if (!found || performance.now() - found.at > KEPT_MS) return next.handle(request);
    return from(found.reply.then(async (reply) => ({ reply, body: await reply.json() }))).pipe(
      // The line failed, or the reply is no JSON.
      catchError(() => next.handle(request)),
      switchMap((got) => {
        if (!('reply' in got)) return [got];
        const { status, statusText, url, ok } = got.reply;
        if (ok) return [new HttpResponse({ status, statusText, url, body: got.body })];
        throw new HttpErrorResponse({ status, statusText, url, error: got.body });
      }),
    );
  }
}
