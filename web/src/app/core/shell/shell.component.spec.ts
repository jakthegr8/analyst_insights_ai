import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { Component, NgModule } from '@angular/core';
import { ComponentFixture, fakeAsync, flush, TestBed, tick } from '@angular/core/testing';
import { PreloadAllModules, Router, RouterModule, RouterPreloader } from '@angular/router';
import { NgxUiLoaderService } from 'ngx-ui-loader';

import { CoreModule } from '../core.module';
import { ShellComponent } from './shell.component';

@Component({ selector: 'aia-first', standalone: false, template: '<p>first</p>' })
class FirstComponent {}

@Component({ selector: 'aia-other', standalone: false, template: '<p>other</p>' })
class OtherComponent {}

@NgModule({
  declarations: [OtherComponent],
  imports: [RouterModule.forChild([{ path: '', component: OtherComponent }])],
})
class OtherModule {}

/** Asks for the code of the screen `other`. A test says when the code arrives. */
let fetchCode: jasmine.Spy<() => Promise<typeof OtherModule>>;

@NgModule({
  declarations: [FirstComponent],
  imports: [
    RouterModule.forRoot(
      [
        { path: 'first', component: FirstComponent },
        { path: 'other', loadChildren: () => fetchCode() },
      ],
      { useHash: true, preloadingStrategy: PreloadAllModules },
    ),
  ],
})
class RoutesModule {}

describe('The loader of the shell', () => {
  let router: Router;
  let loader: NgxUiLoaderService;
  let fixture: ComponentFixture<ShellComponent>;
  let arrive: (code: typeof OtherModule) => void;

  /** The router goes on to its next wait. */
  const moment = () => new Promise((resolve) => setTimeout(resolve));

  beforeEach(() => {
    fetchCode = jasmine
      .createSpy('fetchCode')
      .and.returnValue(new Promise<typeof OtherModule>((resolve) => (arrive = resolve)));
    TestBed.configureTestingModule({
      imports: [CoreModule, RoutesModule],
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    router = TestBed.inject(Router);
    loader = TestBed.inject(NgxUiLoaderService);
    fixture = TestBed.createComponent(ShellComponent);
    fixture.detectChanges();
    // The application starts the fetch ahead when its root component is there, after the shell
    // listens to the router. A test has no such start.
    TestBed.inject(RouterPreloader).setUpPreloading();
  });

  it('The code of a screen loads: a navigation that waits for it shows the loader', async () => {
    const start = spyOn(loader, 'start');
    const stop = spyOn(loader, 'stop');
    const opened = router.navigateByUrl('/other');
    await moment();
    expect(start.calls.allArgs()).toEqual([['screen']]);
    expect(stop).not.toHaveBeenCalled();

    arrive(OtherModule);
    await opened;
    expect(stop.calls.allArgs()).toEqual([['screen']]);
  });

  it('stops the loader when the navigation ends before the code has arrived', async () => {
    const start = spyOn(loader, 'start');
    const stop = spyOn(loader, 'stop');
    void router.navigateByUrl('/other');
    await moment();
    await router.navigateByUrl('/first');
    expect(stop.calls.allArgs()).toEqual([['screen']]);

    // The first screen is open: the router fetches the code again, now ahead.
    arrive(OtherModule);
    await moment();
    expect(fetchCode).toHaveBeenCalledTimes(2);
    expect(start.calls.allArgs()).toEqual([['screen']]);
    expect(stop.calls.allArgs()).toEqual([['screen']]);
  });

  it('stops the loader when the code of a screen cannot be fetched', async () => {
    const start = spyOn(loader, 'start');
    const stop = spyOn(loader, 'stop');
    fetchCode.and.callFake(() => Promise.reject(new Error('offline')));
    await expectAsync(router.navigateByUrl('/other')).toBeRejected();
    expect(start.calls.allArgs()).toEqual([['screen']]);
    expect(stop.calls.allArgs()).toEqual([['screen']]);
  });

  it('fetches the code at the click when the fetch ahead failed', async () => {
    const start = spyOn(loader, 'start');
    fetchCode.and.callFake(() =>
      fetchCode.calls.count() === 1
        ? Promise.reject(new Error('offline'))
        : Promise.resolve(OtherModule),
    );
    await router.navigateByUrl('/first');
    await moment();
    await router.navigateByUrl('/other');
    expect(fetchCode).toHaveBeenCalledTimes(2);
    expect(router.url).toBe('/other');
    expect(start.calls.allArgs()).toEqual([['screen']]);
  });

  it('The code of the other screens is fetched ahead: no loader shows for it', async () => {
    const start = spyOn(loader, 'start');
    await router.navigateByUrl('/first');
    expect(fetchCode).toHaveBeenCalledTimes(1);
    arrive(OtherModule);
    await moment();
    // The other screen then opens with the code that is there.
    await router.navigateByUrl('/other');
    expect(fetchCode).toHaveBeenCalledTimes(1);
    expect(start).not.toHaveBeenCalled();
  });

  it('opens a screen whose code is still on its way with no loader', async () => {
    const start = spyOn(loader, 'start');
    await router.navigateByUrl('/first');
    const opened = router.navigateByUrl('/other');
    await moment();
    expect(router.url).toBe('/first');

    arrive(OtherModule);
    await opened;
    expect(router.url).toBe('/other');
    expect(fetchCode).toHaveBeenCalledTimes(1);
    expect(start).not.toHaveBeenCalled();
  });

  it('The loader goes when the data is there: its veil takes no click, and fades', fakeAsync(() => {
    const veil = () => {
      fixture.detectChanges();
      return getComputedStyle(fixture.nativeElement.querySelector('.ngx-overlay'));
    };
    loader.start('data');
    loader.stop('data');
    // A loader shows for 0.3 seconds at least, so that it does not flash.
    tick(299);
    expect(veil().pointerEvents).toBe('auto');
    tick(1);
    // The library keeps the veil on the page for one second more.
    expect(veil().display).toBe('block');
    expect(veil().pointerEvents).toBe('none');
    expect(veil().transitionDuration).toBe('0.15s');
    expect(veil().transitionDelay).toBe('0s');
    flush();
    expect(veil().display).toBe('none');
  }));

  it('keeps the veil whole over a wait that starts when another has just ended', fakeAsync(() => {
    const part: HTMLElement = fixture.nativeElement.querySelector('.ngx-overlay');
    loader.start('code');
    tick(300);
    loader.stop('code');
    loader.start('session');
    fixture.detectChanges();
    // The library marks the veil as closing for one second more, also over the new wait.
    expect(part.classList).toContain('foreground-closing');
    const veil = getComputedStyle(part);
    expect(veil.opacity).toBe('1');
    expect(veil.pointerEvents).toBe('auto');
    expect(veil.transitionDuration).toBe('0s');
    loader.stop('session');
    flush();
  }));
});
