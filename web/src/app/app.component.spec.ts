import { provideHttpClient } from '@angular/common/http';
import { TestBed } from '@angular/core/testing';
import { Router, RouterModule } from '@angular/router';

import { routes } from './app-routing.module';
import { AppComponent } from './app.component';
import { CLASSIC_VIEW } from './core/classic-view';
import { CoreModule } from './core/core.module';

/** The ask screen of the start route when the browser keeps no view. */
const ASK = CLASSIC_VIEW ? 'ask' : 'chat';

describe('AppComponent', () => {
  beforeEach(async () => {
    await TestBed.configureTestingModule({
      declarations: [AppComponent],
      imports: [CoreModule, RouterModule.forRoot(routes, { useHash: true })],
      providers: [provideHttpClient()],
    }).compileComponents();
  });

  // Opening `#/chat` keeps the chat view in the browser. The next test starts with none.
  afterEach(() => localStorage.clear());

  it('shows the shell with the outlet of the screens', () => {
    const fixture = TestBed.createComponent(AppComponent);
    fixture.detectChanges();
    const page: HTMLElement = fixture.nativeElement;
    expect(page.querySelector('aia-shell')).not.toBeNull();
    expect(page.querySelector('router-outlet')).not.toBeNull();
  });

  it('has a route for each screen of the contract, each with code of its own', () => {
    const screens = routes.filter((route) => route.loadChildren);
    expect(screens.map((route) => route.path)).toEqual([
      'sign-in',
      ...(CLASSIC_VIEW ? ['ask'] : []),
      'reports/:document_id',
      'reports',
      'coverage',
      'results',
      'notes',
      'chat',
    ]);
  });

  it('opens each screen by its hash route', async () => {
    const router = TestBed.inject(Router);
    const fixture = TestBed.createComponent(AppComponent);
    const screens = [
      ['/sign-in', 'sign-in'],
      ['/ask', ASK],
      ['/reports/RPT000123', 'report'],
      ['/reports', 'search'],
      ['/coverage', 'coverage'],
      ['/results', 'results'],
      ['/results/RPT000123', 'results-detail'],
      ['/', ASK],
      ['/no-such-screen', ASK],
      ['/chat', 'chat'],
    ];
    for (const [url, screen] of screens) {
      await router.navigateByUrl(url);
      fixture.detectChanges();
      const shown = (fixture.nativeElement as HTMLElement).querySelector('[data-screen]');
      expect(shown?.getAttribute('data-screen')).withContext(url).toBe(screen);
    }
  });

  it('The classic view is switched off: its address opens the same conversation in the chat', async () => {
    if (CLASSIC_VIEW) return pending('The classic view is on.');
    localStorage.setItem('aia.view', 'classic'); // the choice of an earlier visit
    const router = TestBed.inject(Router);
    const fixture = TestBed.createComponent(AppComponent);
    await router.navigateByUrl('/ask?conversation=c1');
    fixture.detectChanges();
    expect(router.url).toBe('/chat?conversation=c1');
    expect(fixture.nativeElement.querySelector('[data-screen="chat"]')).not.toBeNull();
  });

  it('The browser keeps the view: the start route opens the ask screen of the kept view', async () => {
    localStorage.setItem('aia.view', 'chat');
    const router = TestBed.inject(Router);
    const fixture = TestBed.createComponent(AppComponent);
    for (const url of ['/', '/no-such-screen']) {
      await router.navigateByUrl(url);
      fixture.detectChanges();
      expect(router.url).withContext(url).toBe('/chat');
      const shown = (fixture.nativeElement as HTMLElement).querySelector('[data-screen]');
      expect(shown?.getAttribute('data-screen')).withContext(url).toBe('chat');
    }
  });
});
