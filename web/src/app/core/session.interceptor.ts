import {
  HttpErrorResponse,
  HttpEvent,
  HttpHandler,
  HttpInterceptor,
  HttpRequest,
} from '@angular/common/http';
import { inject, Injectable, Injector } from '@angular/core';
import { Observable, tap } from 'rxjs';

import { SessionService } from './session.service';

/** A 401 reply on any call ends the session on the screen. */
@Injectable()
export class SessionInterceptor implements HttpInterceptor {
  // The session service itself needs `HttpClient`, so it is taken at the first 401.
  private readonly injector = inject(Injector);

  intercept(request: HttpRequest<unknown>, next: HttpHandler): Observable<HttpEvent<unknown>> {
    return next.handle(request).pipe(
      tap({
        error: (error: HttpErrorResponse) => {
          // On `/api/session` itself a 401 says "nobody is signed in" or "sign-in failed".
          if (error.status === 401 && request.url !== '/api/session') {
            this.injector.get(SessionService).end();
          }
        },
      }),
    );
  }
}
