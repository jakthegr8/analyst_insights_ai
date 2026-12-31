import {
  HTTP_INTERCEPTORS,
  HttpClient,
  HttpErrorResponse,
  provideHttpClient,
  withInterceptorsFromDi,
} from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { firstValueFrom } from 'rxjs';

import { AheadInterceptor, askAhead, firstData } from './ahead';

describe('Data that is asked for early', () => {
  let http: HttpClient;
  let server: HttpTestingController;
  let asked: jasmine.Spy;
  const reply = (body: unknown, status = 200) =>
    Promise.resolve(new Response(JSON.stringify(body), { status }));
  const read = (address: string) => firstValueFrom(http.get(address));

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(withInterceptorsFromDi()),
        provideHttpClientTesting(),
        { provide: HTTP_INTERCEPTORS, useClass: AheadInterceptor, multi: true },
      ],
    });
    http = TestBed.inject(HttpClient);
    server = TestBed.inject(HttpTestingController);
    asked = spyOn(window, 'fetch').and.callFake(() => reply({ early: true }));
  });

  afterEach(() => {
    http.delete('/api/clear').subscribe(); // the next test starts with nothing on its way
    server.expectOne('/api/clear').flush(null);
    server.verify();
  });

  it('names the first data of a screen, and of a list only while its address has no choice', () => {
    expect(firstData('#/results')).toEqual(['/api/results']);
    expect(firstData('#/results?quarter=Q3')).toEqual([]);
    expect(firstData('#/reports/RPT000124?page=2')).toEqual(['/api/reports/RPT000124']);
    expect(firstData('#/notes/new')).toEqual([]);
    expect(firstData('')).toEqual([]);
  });

  it('gives a reply to one call only, and asks for it once', async () => {
    askAhead(['/api/results']);
    askAhead(['/api/results']);
    expect(asked).toHaveBeenCalledTimes(1);
    expect(await read('/api/results')).toEqual({ early: true });
    const second = read('/api/results');
    server.expectOne('/api/results').flush({ early: false });
    expect(await second).toEqual({ early: false });
  });

  it('gives an error of the server as an error, with its body', async () => {
    asked.and.callFake(() => reply({ error: { code: 'restricted' } }, 403));
    askAhead(['/api/reports/RPT1']);
    const error: HttpErrorResponse = await read('/api/reports/RPT1').catch((fault) => fault);
    expect([error.status, error.error]).toEqual([403, { error: { code: 'restricted' } }]);
  });

  it('asks again when the line failed', async () => {
    asked.and.callFake(() => Promise.reject(new TypeError('no line')));
    askAhead(['/api/results']);
    const second = read('/api/results');
    await new Promise((resolve) => setTimeout(resolve));
    server.expectOne('/api/results').flush({ early: false });
    expect(await second).toEqual({ early: false });
  });

  it('does not use a reply that is old, or from before a change', async () => {
    const clock = spyOn(performance, 'now').and.returnValue(0);
    askAhead(['/api/results']);
    clock.and.returnValue(10_001);
    const late = read('/api/results');
    server.expectOne('/api/results').flush({ early: false });
    expect(await late).toEqual({ early: false });

    askAhead(['/api/notes']);
    http.post('/api/notes', {}).subscribe();
    server.expectOne({ method: 'POST', url: '/api/notes' }).flush({});
    const after = read('/api/notes');
    server.expectOne({ method: 'GET', url: '/api/notes' }).flush({ early: false });
    expect(await after).toEqual({ early: false });
  });
});
