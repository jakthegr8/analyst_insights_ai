import {
  HTTP_INTERCEPTORS,
  HttpErrorResponse,
  provideHttpClient,
  withInterceptorsFromDi,
} from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { BehaviorSubject } from 'rxjs';

import { session } from '../shared/answer/samples';
import { SessionState } from './api.types';
import { ReportFilesService } from './report-files.service';
import { SessionInterceptor } from './session.interceptor';
import { SessionService } from './session.service';

describe('ReportFilesService', () => {
  const PDF = new Blob(['%PDF'], { type: 'application/pdf' });
  const OTHER = new Blob(['%PDF other'], { type: 'application/pdf' });
  const NOT_MODIFIED = { status: 304, statusText: 'Not Modified' };
  let http: HttpTestingController;
  let files: ReportFilesService;
  let state: BehaviorSubject<SessionState | null>;
  let end: jasmine.Spy;

  /** A file that counts as one of this size: the service reads the size only. */
  const sized = (megabytes: number) =>
    Object.defineProperty(new Blob(['%PDF']), 'size', { value: megabytes * 1024 * 1024 });

  /** A request for the file of a report, with no reply yet. */
  function ask(number: string) {
    const got: { file?: Blob; error?: HttpErrorResponse } = {};
    const asking = files.get(number).subscribe({
      next: (file) => (got.file = file),
      error: (error: HttpErrorResponse) => (got.error = error),
    });
    const request = http.expectOne(`/api/reports/${number}/file`);
    return { got, asking, request, tag: request.request.headers.get('If-None-Match') };
  }

  /** One open, at a server that replies 304 to a tag and sends `file` to a request with none. */
  function open(number: string, file = PDF) {
    const { got, request, tag } = ask(number);
    if (tag) request.flush(null, NOT_MODIFIED);
    else request.flush(file, { headers: { ETag: `"${number}"` } });
    return { tag, file: got.file };
  }

  beforeEach(() => {
    state = new BehaviorSubject<SessionState | null>(session);
    end = jasmine.createSpy('end');
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(withInterceptorsFromDi()),
        provideHttpClientTesting(),
        { provide: HTTP_INTERCEPTORS, useClass: SessionInterceptor, multi: true },
        { provide: SessionService, useValue: { state$: state, end } },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    files = TestBed.inject(ReportFilesService);
  });

  afterEach(() => http.verify());

  it('A report is opened a second time: the request names the kept file, and 304 gives it', () => {
    const first = open('RPT000124');
    expect(first.tag).toBeNull();
    expect(first.file).toBe(PDF);

    const second = open('RPT000124');
    expect(second.tag).toBe('"RPT000124"');
    expect(second.file).toBe(PDF);
    // `HttpClient` gives the reply 304 as an error: it is no lost session, and no failure.
    expect(end).not.toHaveBeenCalled();
    expect(open('RPT000124').file).toBe(PDF);
  });

  it('A report is opened a second time: a file that the server sends replaces the kept one', () => {
    open('RPT000124');
    const again = ask('RPT000124');
    again.request.flush(OTHER, { headers: { ETag: 'W/"loaded again"' } });
    expect(again.got.file).toBe(OTHER);

    const third = open('RPT000124');
    expect(third.tag).toBe('W/"loaded again"');
    expect(third.file).toBe(OTHER);
  });

  it('A kept file of a report that was withdrawn: the refusal passes on, the file is dropped', () => {
    for (const status of [404, 403, 500]) {
      open('RPT000124');
      const refused = ask('RPT000124');
      expect(refused.tag).toBe('"RPT000124"');
      refused.request.flush(new Blob(['{}']), { status, statusText: 'No' });
      expect(refused.got.error?.status).toBe(status);
      expect(refused.got.file).toBeUndefined();
      expect(open('RPT000124').tag).withContext(`after ${status}`).toBeNull();
    }
  });

  it('A kept file of a report that was withdrawn: a cancelled request drops the file too', () => {
    open('RPT000124');
    const cancelled = ask('RPT000124');
    cancelled.asking.unsubscribe();
    expect(cancelled.request.cancelled).toBeTrue();
    expect(open('RPT000124').tag).toBeNull();
  });

  it('passes a 304 on as an error when it holds no file of the report', () => {
    const asked = ask('RPT000124');
    asked.request.flush(null, NOT_MODIFIED);
    expect(asked.got.error?.status).toBe(304);
    expect(asked.got.file).toBeUndefined();
  });

  it('does not keep a file that came with no tag', () => {
    ask('RPT000124').request.flush(PDF);
    expect(open('RPT000124').tag).toBeNull();
  });

  it('More files than the page keeps: the file that was used longest ago goes first', () => {
    const numbers = ['RPT000001', 'RPT000002', 'RPT000003', 'RPT000004', 'RPT000005'];
    numbers.forEach((number) => open(number));
    expect(open('RPT000001').tag).toBe('"RPT000001"'); // used now: RPT000002 is the oldest
    open('RPT000006');
    expect(open('RPT000001').tag).toBe('"RPT000001"');
    expect(open('RPT000002').tag).toBeNull();
    // RPT000002 came back as the sixth, and RPT000003 went for it.
    expect(open('RPT000003').tag).toBeNull();
    expect(open('RPT000006').tag).toBe('"RPT000006"');
  });

  it('More files than the page keeps: 64 MB together, and no file of more than that', () => {
    open('RPT000001', sized(30));
    open('RPT000002', sized(30));
    open('RPT000003', sized(30)); // 90 MB together: the oldest goes
    expect(open('RPT000002').tag).toBe('"RPT000002"');
    expect(open('RPT000003').tag).toBe('"RPT000003"');
    expect(open('RPT000001').tag).toBeNull();

    const large = sized(65);
    expect(open('RPT000004', large).file).toBe(large);
    expect(open('RPT000004', large).tag).toBeNull();
    // A file that is not kept takes the place of no other.
    expect(open('RPT000001').tag).toBe('"RPT000001"');
    expect(open('RPT000003').tag).toBe('"RPT000003"');
  });

  it('The kept files go at sign-out: and when the session ends or another user signs in', () => {
    open('RPT000124');
    state.next(null); // sign-out, and a session that ended: nobody is signed in
    state.next(session);
    expect(open('RPT000124').tag).toBeNull();

    // The same user with other values of the session keeps the files.
    state.next({ ...session, report_count: 209 });
    expect(open('RPT000124').tag).toBe('"RPT000124"');

    state.next({ ...session, user: { ...session.user, user_key: 'u_sample0p02' } });
    expect(open('RPT000124').tag).toBeNull();
  });

  it('The kept files go at sign-out: a file that is on its way then is not kept', () => {
    const late = ask('RPT000124');
    state.next(null);
    expect(late.request.cancelled).toBeTrue();
    expect(late.got.file).toBeUndefined();
    state.next(session);
    expect(open('RPT000124').tag).toBeNull();
  });
});
