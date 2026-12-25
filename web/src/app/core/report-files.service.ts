import { HttpErrorResponse } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import {
  catchError,
  defer,
  distinctUntilChanged,
  map,
  Observable,
  of,
  skip,
  takeUntil,
  throwError,
} from 'rxjs';

import { ApiService } from './api.service';
import { SessionService } from './session.service';

const KEPT_FILES = 5;
const KEPT_BYTES = 64 * 1024 * 1024;

/**
 * The one way to the file of a report (docs/specs/09-web-ui.md, "The report screen shows one
 * report"). It keeps the files that it got, in the memory of the page only, and asks the server
 * at every use: a report can be withdrawn or restricted in between.
 */
@Injectable({ providedIn: 'root' })
export class ReportFilesService {
  private readonly api = inject(ApiService);
  /** From now on another user is signed in, or nobody. */
  private readonly otherUser = inject(SessionService).state$.pipe(
    map((state) => state?.user.user_key),
    distinctUntilChanged(),
    skip(1), // the user of this moment
  );

  /** By report, with the tag that the server gave. The file that was used longest ago is first. */
  private readonly kept = new Map<string, { file: Blob; tag: string }>();

  constructor() {
    // The next user of this browser must not get a file from this memory.
    this.otherUser.subscribe(() => this.kept.clear());
  }

  /** The file of a report: the kept one when the server replies 304 to its tag. */
  get(documentId: string): Observable<Blob> {
    return defer(() => {
      const copy = this.kept.get(documentId);
      // Not kept until the reply: the screen cancels this request when the report is refused.
      this.kept.delete(documentId);
      return this.api.getReportFile(documentId, copy?.tag).pipe(
        map((reply) => this.keep(documentId, reply.body as Blob, reply.headers.get('ETag'))),
        catchError((error: HttpErrorResponse) =>
          error.status === 304 && copy
            ? of(this.keep(documentId, copy.file, copy.tag))
            : throwError(() => error),
        ),
        takeUntil(this.otherUser),
      );
    });
  }

  /** Keeps the file as the one used last, and drops the oldest ones over a limit. */
  private keep(documentId: string, file: Blob, tag: string | null): Blob {
    if (tag && file.size <= KEPT_BYTES) {
      this.kept.set(documentId, { file, tag });
      let bytes = 0;
      for (const copy of this.kept.values()) bytes += copy.file.size;
      for (const [oldest, copy] of this.kept) {
        if (this.kept.size <= KEPT_FILES && bytes <= KEPT_BYTES) break;
        this.kept.delete(oldest);
        bytes -= copy.file.size;
      }
    }
    return file;
  }
}
