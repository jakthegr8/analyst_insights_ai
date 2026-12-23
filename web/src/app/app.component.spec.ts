import { provideHttpClient } from '@angular/common/http';
import { TestBed } from '@angular/core/testing';
import { Router, RouterModule } from '@angular/router';

import { routes } from './app-routing.module';
import { AppComponent } from './app.component';
import { CoreModule } from './core/core.module';

describe('AppComponent', () => {
  beforeEach(async () => {
    await TestBed.configureTestingModule({
      declarations: [AppComponent],
      imports: [CoreModule, RouterModule.forRoot(routes, { useHash: true })],
      providers: [provideHttpClient()],
    }).compileComponents();
  });

  it('shows the shell with the outlet of the screens', () => {
    const fixture = TestBed.createComponent(AppComponent);
    fixture.detectChanges();
    const page: HTMLElement = fixture.nativeElement;
    expect(page.querySelector('aia-shell')).not.toBeNull();
    expect(page.querySelector('router-outlet')).not.toBeNull();
  });

  it('has a route for each screen of the contract, each loaded when it is opened', () => {
    const screens = routes.filter((route) => route.loadChildren);
    expect(screens.map((route) => route.path)).toEqual([
      'sign-in',
      'ask',
      'reports/:document_id',
      'reports',
      'coverage',
    ]);
  });

  it('opens each screen by its hash route', async () => {
    const router = TestBed.inject(Router);
    const fixture = TestBed.createComponent(AppComponent);
    const screens = [
      ['/sign-in', 'sign-in'],
      ['/ask', 'ask'],
      ['/reports/RPT000123', 'report'],
      ['/reports', 'search'],
      ['/coverage', 'coverage'],
      ['/', 'ask'],
      ['/no-such-screen', 'ask'],
    ];
    for (const [url, screen] of screens) {
      await router.navigateByUrl(url);
      fixture.detectChanges();
      const shown = (fixture.nativeElement as HTMLElement).querySelector('[data-screen]');
      expect(shown?.getAttribute('data-screen')).withContext(url).toBe(screen);
    }
  });
});
