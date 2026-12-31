import { HttpErrorResponse, provideHttpClient, withInterceptorsFromDi } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { Component, NgModule } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Router, RouterModule } from '@angular/router';
import { NgxUiLoaderService } from 'ngx-ui-loader';

import { session } from '../shared/answer/samples';
import { ApiService } from './api.service';
import { CoreModule } from './core.module';
import { sessionGuard } from './session.guard';
import { SessionService } from './session.service';
import { ShellComponent } from './shell/shell.component';
import { ViewService } from './view.service';
import { waitText } from './wait-text';

@Component({ standalone: false, template: '<p>screen</p>' })
class ScreenComponent {}

@Component({ standalone: false, template: '<p>later</p>' })
class LaterComponent {}

@NgModule({
  declarations: [LaterComponent],
  imports: [RouterModule.forChild([{ path: '', component: LaterComponent }])],
})
class LaterModule {}

/** The code of the screen `later`. A test says when it arrives. */
let later: Promise<typeof LaterModule>;

@NgModule({
  declarations: [ScreenComponent],
  imports: [
    RouterModule.forRoot(
      [
        { path: 'sign-in', component: ScreenComponent },
        { path: 'later', loadChildren: () => later, canActivate: [sessionGuard] },
        { path: '**', component: ScreenComponent, canActivate: [sessionGuard] },
      ],
      { useHash: true },
    ),
  ],
})
class RoutesModule {}

const refused = { status: 401, statusText: 'Unauthorized' };
const body = { error: { code: 'not_signed_in', message: 'Sign in to continue.' } };

describe('The shell and the session', () => {
  let http: HttpTestingController;
  let router: Router;
  let service: SessionService;
  let fixture: ComponentFixture<ShellComponent>;
  let page: HTMLElement;

  const part = (id: string) => page.querySelector<HTMLElement>(`[data-testid="${id}"]`);
  const settle = async () => {
    await fixture.whenStable();
    fixture.detectChanges();
  };

  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [CoreModule, RoutesModule],
      providers: [provideHttpClient(withInterceptorsFromDi()), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    router = TestBed.inject(Router);
    service = TestBed.inject(SessionService);
    // The header of the shell. `chat-frame.component.spec.ts` has the frame of the chat view.
    TestBed.inject(ViewService).set('classic');
    fixture = TestBed.createComponent(ShellComponent);
    page = fixture.nativeElement;
    fixture.detectChanges();
  });

  afterEach(async () => {
    http.verify();
    await router.navigateByUrl('/sign-in');
  });

  /** The call of the guard. The router runs its guards a moment after the navigation starts. */
  async function sessionCall() {
    await new Promise((resolve) => setTimeout(resolve));
    return http.expectOne('/api/session');
  }

  async function open(url: string, state = session): Promise<void> {
    const opened = router.navigateByUrl(url);
    (await sessionCall()).flush(state);
    await opened;
    await settle();
  }

  it('A deep link without a session: the guard routes to sign-in and keeps the route', async () => {
    const opened = router.navigateByUrl('/reports/RPT000123');
    (await sessionCall()).flush(body, refused);
    await opened;
    expect(router.url).toBe('/sign-in?next=%2Freports%2FRPT000123');
    expect(service.ended).toBeFalse();
  });

  it('routes to sign-in while the password is temporary', async () => {
    await open('/ask', { ...session, must_change_password: true });
    expect(router.url).toBe('/sign-in?next=%2Fask');
    expect(part('navigation')).toBeNull();
  });

  it('shows the navigation, the display name with the side, and sign-out', async () => {
    await open('/ask');
    expect([...page.querySelectorAll('nav a')].map((link) => link.textContent?.trim())).toEqual([
      'Ask',
      'Reports',
      'Coverage and ratings',
      'Results',
      'AI agents and API',
    ]);
    expect(page.querySelector('[aria-current="page"]')?.textContent).toContain('Ask');
    expect(part('user')?.textContent?.replace(/\s+/g, ' ').trim()).toBe('Analyst A · Sell side');
    expect(service.reportCount).toBe(208);
  });

  it('The session ends during use: a 401 on any call leads to sign-in', async () => {
    await open('/reports?page=2');
    TestBed.inject(ApiService)
      .listReports()
      .subscribe({ error: () => undefined });
    http.expectOne('/api/reports').flush(body, refused);
    await settle();
    expect(router.url).toBe('/sign-in?next=%2Freports%3Fpage%3D2');
    expect(service.state).toBeNull();
    expect(service.ended).toBeTrue();
  });

  it('Sign-out: deletes the session on the server and shows the sign-in screen', async () => {
    await open('/ask');
    part('sign-out')?.click();
    http.expectOne({ method: 'DELETE', url: '/api/session' }).flush(null, {
      status: 204,
      statusText: 'No Content',
    });
    await settle();
    expect(router.url).toBe('/sign-in');
    expect(part('user')).toBeNull();
  });

  it('says that the user is still signed in when sign-out fails', async () => {
    await open('/ask');
    part('sign-out')?.click();
    http
      .expectOne('/api/session')
      .flush(null, { status: 500, statusText: 'Internal Server Error' });
    await settle();
    expect(page.querySelector('[role="alert"]')?.textContent).toContain('still signed in');
    expect(router.url).toBe('/ask');
  });

  it('shows that sign-out waits, and sends one call for two presses', async () => {
    await open('/ask');
    part('sign-out')?.click();
    part('sign-out')?.click();
    fixture.detectChanges();
    expect(part('sign-out')?.getAttribute('aria-busy')).toBe('true');
    expect(part('sign-out')?.textContent?.trim()).toBe('Signing out…');
    http
      .expectOne({ method: 'DELETE', url: '/api/session' })
      .flush(null, { status: 500, statusText: 'Internal Server Error' });
    await settle();
    expect(part('sign-out')?.getAttribute('aria-busy')).toBe('false');
    expect(part('sign-out')?.textContent?.trim()).toBe('Sign out');
  });

  it('The code of a screen loads: the loader shows until it has arrived', async () => {
    const loader = TestBed.inject(NgxUiLoaderService);
    const start = spyOn(loader, 'start');
    const stop = spyOn(loader, 'stop');
    let arrive!: (code: typeof LaterModule) => void;
    later = new Promise((resolve) => (arrive = resolve));

    const opened = router.navigateByUrl('/later');
    await new Promise((resolve) => setTimeout(resolve));
    expect(start.calls.allArgs()).toEqual([['screen']]);
    expect(stop).not.toHaveBeenCalled();

    arrive(LaterModule);
    // Then the guard reads the session: no screen is open yet, so the loader shows that too.
    (await sessionCall()).flush(session);
    await opened;
    expect(router.url).toBe('/later');
    expect(start.calls.allArgs()).toEqual([['screen'], ['session']]);
    expect(stop.calls.allArgs()).toEqual([['screen'], ['session']]);
  });

  it('shows a fixed text with a retry control when the session cannot be read', async () => {
    const opened = router.navigateByUrl('/ask');
    (await sessionCall()).flush(null, { status: 500, statusText: 'Internal Server Error' });
    await opened;
    await settle();
    expect(part('load-failed')?.textContent).toContain('This could not be loaded.');
    expect(part('load-failed')?.querySelector('button')?.textContent).toContain('Try again');
  });

  it('calls each operation of the API description at its address', () => {
    const api = TestBed.inject(ApiService);
    const calls: [{ subscribe(): unknown }, string, string][] = [
      [api.getHealth(), 'GET', '/healthz'],
      [api.signIn({ sign_in_name: 'P01', password: 'x' }), 'POST', '/api/session'],
      [api.getSession(), 'GET', '/api/session'],
      [api.signOut(), 'DELETE', '/api/session'],
      [
        api.changePassword({ current_password: 'x', new_password: 'y' }),
        'POST',
        '/api/session/password',
      ],
      [api.createTurn({ origin: 'ask', question: 'x' }), 'POST', '/api/turns'],
      [api.getTurn('t1'), 'GET', '/api/turns/t1'],
      [api.sendFeedback('t1', { rating: 'up' }), 'POST', '/api/turns/t1/feedback'],
      [api.recordCopy('t1'), 'POST', '/api/turns/t1/copy'],
      [api.listConversations(), 'GET', '/api/conversations'],
      [api.getConversation('c1'), 'GET', '/api/conversations/c1'],
      [api.deleteConversation('c1'), 'DELETE', '/api/conversations/c1'],
      [api.readAloud('A text.'), 'POST', '/api/speech'],
      [api.transcribe(new Blob(['x'], { type: 'audio/webm' })), 'POST', '/api/speech/transcription'],
      [api.listStarters({ screen: 'ask' }), 'GET', '/api/starters?screen=ask'],
      [api.searchCompanies('a&b'), 'GET', '/api/companies?q=a%26b'],
      [api.searchCompanies('ab', true), 'GET', '/api/companies?q=ab&with_reports=true'],
      [
        api.listReports({ company: 'ZZRL:XZZA', sector: undefined, page_size: 20 }),
        'GET',
        '/api/reports?company=ZZRL:XZZA&page_size=20',
      ],
      [api.getReportFacets(), 'GET', '/api/reports/facets'],
      [api.getReport('RPT000123'), 'GET', '/api/reports/RPT000123'],
      [api.getReportFile('RPT000123'), 'GET', '/api/reports/RPT000123/file'],
      [api.getCoverage({ mine: true }), 'GET', '/api/coverage?mine=true'],
      [api.getBrief(), 'GET', '/api/brief'],
      [api.getMyList(), 'GET', '/api/my-list'],
      [api.putMyList({ company_keys: [] }), 'PUT', '/api/my-list'],
    ];
    for (const [call, method, url] of calls) {
      call.subscribe();
      const sent = http.match((request) => request.method === method);
      expect(sent.map(({ request }) => request.urlWithParams)).toEqual([url]);
    }
  });

  it('gives the wait of a 429 reply in seconds, minutes or hours', () => {
    const text = (seconds?: string) =>
      waitText(
        new HttpErrorResponse({
          headers: new HttpErrorResponse({}).headers.set('Retry-After', seconds ?? ''),
        }),
      );
    expect(text('1')).toBe('in 1 second');
    expect(text('119')).toBe('in 119 seconds');
    expect(text('120')).toBe('in 2 minutes');
    expect(text('121')).toBe('in 3 minutes');
    expect(text('7199')).toBe('in 120 minutes');
    expect(text('7200')).toBe('in 2 hours');
    expect(text('7201')).toBe('in 3 hours');
    expect(text()).toBe('later');
  });
});
