import { Component, inject } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Router, RouterModule } from '@angular/router';

import { CLASSIC_VIEW } from './classic-view';
import { ViewService } from './view.service';

@Component({ standalone: false, template: '<p>screen</p>' })
class ScreenComponent {}

@Component({
  standalone: false,
  template: '<button type="button">Chat</button><main tabindex="-1"><router-outlet /></main>',
})
class FrameComponent {}

/** A test of the choice between the two views. It waits while the classic view is switched off. */
const withClassic = CLASSIC_VIEW ? it : xit;

describe('ViewService', () => {
  let router: Router;
  let fixture: ComponentFixture<FrameComponent>;

  /** Starts the application. The view service reads what the browser keeps at this moment. */
  function start(): ViewService {
    TestBed.configureTestingModule({
      declarations: [ScreenComponent, FrameComponent],
      imports: [
        RouterModule.forRoot([
          { path: 'ask', component: ScreenComponent },
          { path: 'chat', component: ScreenComponent },
          { path: 'reports', component: ScreenComponent },
          { path: '', pathMatch: 'full', redirectTo: () => inject(ViewService).askRoute },
        ]),
      ],
    });
    router = TestBed.inject(Router);
    fixture = TestBed.createComponent(FrameComponent);
    fixture.detectChanges();
    return TestBed.inject(ViewService);
  }

  afterEach(() => localStorage.clear());

  withClassic('starts with the classic view', async () => {
    const view = start();
    expect(view.view).toBe('classic');
    await router.navigateByUrl('/');
    expect(router.url).toBe('/ask');
  });

  it('starts with the view that the browser keeps', async () => {
    localStorage.setItem('aia.view', 'chat');
    const view = start();
    expect(view.view).toBe('chat');
    await router.navigateByUrl('/');
    expect(router.url).toBe('/chat');
  });

  it('The address sets the view: #/chat sets chat, #/ask sets classic, and each is kept', async () => {
    const view = start();
    await router.navigateByUrl('/chat?conversation=c1');
    expect(view.view).toBe('chat');
    expect(localStorage.getItem('aia.view')).toBe('chat');
    await router.navigateByUrl('/reports');
    expect(view.view).withContext('another screen changes nothing').toBe('chat');
    await router.navigateByUrl('/ask');
    expect(view.view).toBe('classic');
    expect(localStorage.getItem('aia.view')).toBe('classic');
  });

  it('The switch keeps the conversation: the ask screen of the other view opens it', async () => {
    const view = start();
    await router.navigateByUrl('/ask?conversation=c1');
    view.use('chat');
    await fixture.whenStable();
    expect(router.url).toBe('/chat?conversation=c1');
    expect(view.view).toBe('chat');
    view.use('classic');
    await fixture.whenStable();
    expect(router.url).toBe('/ask?conversation=c1');
    expect(view.view).toBe('classic');
  });

  it('The switch on another screen: the screen stays, and the focus stays on the switch', async () => {
    const view = start();
    const page: HTMLElement = fixture.nativeElement;
    await router.navigateByUrl('/reports?page=2');
    const control = page.querySelector('button')!;
    control.focus();
    view.use('chat');
    await new Promise((resolve) => setTimeout(resolve));
    expect(router.url).toBe('/reports?page=2');
    expect(view.view).toBe('chat');
    expect(localStorage.getItem('aia.view')).toBe('chat');
    expect(document.activeElement).toBe(control);
  });

  it('The classic view is switched off: the chat view shows, whatever the browser keeps', async () => {
    if (CLASSIC_VIEW) return pending('The classic view is on.');
    localStorage.setItem('aia.view', 'classic');
    const view = start();
    expect(view.view).toBe('chat');
    await router.navigateByUrl('/');
    expect(router.url).toBe('/chat');
  });

  withClassic('works when the browser keeps nothing', () => {
    spyOn(Storage.prototype, 'getItem').and.throwError('no storage');
    spyOn(Storage.prototype, 'setItem').and.throwError('no storage');
    const view = start();
    expect(view.view).toBe('classic');
    view.set('chat');
    expect(view.view).toBe('chat');
  });
});
