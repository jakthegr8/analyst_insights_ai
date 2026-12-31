import { Location } from '@angular/common';
import { BreakpointObserver } from '@angular/cdk/layout';
import { provideHttpClient, withInterceptorsFromDi } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ANIMATION_MODULE_TYPE, Component, NgModule } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Router, RouterModule } from '@angular/router';
import { BehaviorSubject } from 'rxjs';

import { conversation, CONVERSATION_ID, session } from '../../shared/answer/samples';
import { CLASSIC_VIEW } from '../classic-view';
import { CoreModule } from '../core.module';
import { CREDIT } from '../credit';
import { sessionGuard } from '../session.guard';
import { ShellComponent } from '../shell/shell.component';
import { TurnRunnerService } from '../turn-runner.service';
import { ChatFrameService } from './chat-frame.service';

@Component({ standalone: false, template: '<p data-testid="screen">screen</p>' })
class ScreenComponent {}

@NgModule({
  declarations: [ScreenComponent],
  imports: [
    RouterModule.forRoot(
      [
        { path: 'sign-in', component: ScreenComponent },
        { path: '**', component: ScreenComponent, canActivate: [sessionGuard] },
      ],
      { useHash: true },
    ),
  ],
})
class RoutesModule {}

describe('The frame of the chat view', () => {
  let http: HttpTestingController;
  let router: Router;
  let fixture: ComponentFixture<ShellComponent>;
  let page: HTMLElement;
  let narrow: BehaviorSubject<{ matches: boolean }>;
  /** The window is 1,200 pixels wide or less. */
  let middle: BehaviorSubject<{ matches: boolean }>;

  const part = (id: string) => page.querySelector<HTMLElement>(`[data-testid="${id}"]`);
  const words = (element: Element | null) => element?.textContent?.replace(/\s+/g, ' ').trim();
  const side = () => page.querySelector<HTMLElement>('#aia-side');
  const settle = async () => {
    await fixture.whenStable();
    fixture.detectChanges();
    await new Promise((resolve) => setTimeout(resolve));
    fixture.detectChanges();
  };

  beforeEach(() => {
    localStorage.setItem('aia.view', 'chat');
    narrow = new BehaviorSubject<{ matches: boolean }>({ matches: false });
    middle = new BehaviorSubject<{ matches: boolean }>({ matches: false });
    TestBed.configureTestingModule({
      imports: [CoreModule, RoutesModule],
      providers: [
        provideHttpClient(withInterceptorsFromDi()),
        provideHttpClientTesting(),
        { provide: ANIMATION_MODULE_TYPE, useValue: 'NoopAnimations' },
        {
          provide: BreakpointObserver,
          useValue: { observe: (width: string) => (width.includes('900') ? narrow : middle) },
        },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    router = TestBed.inject(Router);
    fixture = TestBed.createComponent(ShellComponent);
    page = fixture.nativeElement;
    fixture.detectChanges();
  });

  afterEach(async () => {
    http.verify();
    await router.navigateByUrl('/sign-in');
    localStorage.clear();
  });

  /** Opens a screen as a signed-in user. The side bar reads the conversations. */
  async function open(url: string, conversations = [conversation], state = session): Promise<void> {
    const opened = router.navigateByUrl(url);
    await new Promise((resolve) => setTimeout(resolve));
    http.expectOne('/api/session').flush(state);
    await opened;
    await settle();
    http.expectOne('/api/conversations').flush({ items: conversations });
    await settle();
  }

  it('shows no frame before the first screen of the chat view opens', () => {
    expect(page.querySelector('header')).toBeNull();
    expect(side()).toBeNull();
  });

  it('The chat screen: the side bar shows, and no header, no tabs and no footer', async () => {
    await open('/chat');
    expect(part('screen')).not.toBeNull();
    expect(page.querySelector('header')).toBeNull();
    expect(page.querySelector('footer')).toBeNull();
    expect([...page.querySelectorAll('[data-testid="navigation"] a')].map(words)).toEqual([
      'Ask',
      'Reports',
      'Coverage and ratings',
      'Results',
      'AI agents and API',
    ]);
    expect(words(page.querySelector('[aria-current="page"]'))).toBe('Ask');
    expect(words(part('user'))).toBe('Analyst A');
    expect(words(part('role'))).toBe('Analyst · Sell side');
    // The switch shows only while there are two views.
    expect(part('view-switch') !== null).toBe(CLASSIC_VIEW);
    expect(part('new-conversation')?.getAttribute('href')).toBe('#/chat');
    const item = part('conversations')?.querySelector('a');
    // The time tells two conversations with one first question apart.
    expect(words(item ?? null)).toBe(`${conversation.title} 26 Sep 2025, 09:14 UTC`);
    expect(item?.getAttribute('title')).toBe(conversation.title);
    expect(item?.getAttribute('href')).toBe(`#/chat?conversation=${CONVERSATION_ID}`);
  });

  it('Every other screen has the header with the menu, and no side bar', async () => {
    await open('/chat');
    await router.navigateByUrl('/reports/RPT000124');
    await settle();
    expect(side()).toBeNull();
    expect(page.querySelector('header')).not.toBeNull();
    expect(page.querySelectorAll('[data-testid="navigation"]').length).toBe(1);
    expect(words(page.querySelector('[data-testid="navigation"] .active'))).toBe('Reports');
    // A report is one step under its screen: the breadcrumb leads back to it.
    const crumbs = [...part('crumb')!.querySelectorAll('a')];
    expect(crumbs.map(words)).toEqual(['Home', 'Reports']);
    expect(crumbs.map((link) => link.getAttribute('href'))).toEqual(['#/chat', '#/reports']);
    await router.navigateByUrl('/chat');
    await settle();
    expect(side()).not.toBeNull();
    http.expectOne('/api/conversations').flush({ items: [] });
  });

  it('The search of the header gives its topic to the screen "Reports", also from that screen', async () => {
    await open('/chat');
    await router.navigateByUrl('/reports');
    await settle();
    for (const topic of ['grain', 'wages']) {
      const field = part('header-search') as HTMLInputElement;
      field.value = topic;
      field.dispatchEvent(new Event('input'));
      fixture.detectChanges();
      field.form!.dispatchEvent(new Event('submit', { cancelable: true }));
      await settle();
      expect(router.url).toBe('/reports');
      expect(TestBed.inject(Location).getState()).toEqual(jasmine.objectContaining({ topic }));
      expect(field.value).toBe('');
    }
  });

  it('The menu names the notes only for an account that has them', async () => {
    await open('/chat', [], { ...session, user: { ...session.user, notes: 'samples' } });
    const link = page.querySelector('[data-testid="navigation"] a[href="#/notes"]');
    expect(words(link)).toBe('My notes');
  });

  it('Many earlier conversations in the chat view: 20 a page in the side bar', async () => {
    const many = Array.from({ length: 23 }, (_, index) => ({
      ...conversation,
      conversation_id: `00000000-0000-4000-8000-0000000000${10 + index}`,
      title: `Question ${index + 1}`,
    }));
    await open('/chat', many);
    const links = () => [...(part('conversations')?.querySelectorAll('a') ?? [])];
    expect(links().length).toBe(20);
    expect(words(part('page'))).toBe('Page 1 of 2');
    // The small form of the page buttons, for the side bar.
    expect(page.querySelector('aia-pager')?.classList).toContain('small');
    (part('next-page') as HTMLElement).click();
    await settle();
    expect(links().map((link) => words(link.querySelector('.title')))).toEqual([
      'Question 21',
      'Question 22',
      'Question 23',
    ]);
    // The field finds a title, and starts at the first page.
    const find = part('find-conversation') as HTMLInputElement;
    const search = async (value: string) => {
      find.value = value;
      find.dispatchEvent(new Event('input'));
      await settle();
    };
    await search('question 17');
    expect(links().map((link) => words(link.querySelector('.title')))).toEqual(['Question 17']);
    await search('zebra');
    expect(words(part('none-found'))).toBe('No conversation has these words.');
    await search('');
    expect(links().length).toBe(20);
  });

  it('marks the conversation of the address, and says when there is none', async () => {
    await open(`/chat?conversation=${CONVERSATION_ID}`);
    expect(part('conversations')?.querySelector('a')?.getAttribute('aria-current')).toBe('true');
    expect(words(page.querySelector('[aria-current="page"]'))).toBe('Ask');
    // "New conversation": the address names no conversation, and no line is the current one.
    await router.navigateByUrl('/chat');
    await settle();
    expect(part('conversations')?.querySelector('[aria-current], .active')).toBeNull();
    TestBed.inject(TurnRunnerService).ended.next();
    http.expectOne('/api/conversations').flush({ items: [] });
    await settle();
    expect(words(part('no-conversations'))).toBe('No earlier conversations.');
  });

  it('The side bar closes to a rail: icons with names, and the browser keeps the state', async () => {
    await open('/chat');
    const toggle = part('side-toggle')!;
    expect(toggle.getAttribute('aria-expanded')).toBe('true');
    expect(toggle.getAttribute('aria-controls')).toBe(side()!.id);
    toggle.focus();
    toggle.click();
    await settle();

    expect(page.querySelector('mat-sidenav-container')?.classList).toContain('rail');
    expect(localStorage.getItem('aia.chat.side')).toBe('closed');
    expect(part('side-toggle')).withContext('the same button').toBe(toggle);
    expect(document.activeElement).toBe(toggle);
    expect(toggle.getAttribute('aria-expanded')).toBe('false');
    expect(toggle.getAttribute('aria-label')).toBe('Show the side bar');
    // An icon keeps the name of its link, for a screen reader and as a tooltip.
    const links = [...page.querySelectorAll('[data-testid="navigation"] a')];
    expect(links.map(words)).toEqual([
      'Ask',
      'Reports',
      'Coverage and ratings',
      'Results',
      'AI agents and API',
    ]);
    expect(links.map((link) => link.getAttribute('title'))).toEqual([
      'Ask',
      'Reports',
      'Coverage and ratings',
      'Results',
      'AI agents and API',
    ]);
    expect(words(part('new-conversation'))).toBe('New conversation');
    expect(part('conversations')).toBeNull();
    expect(part('user')).toBeNull();
    // The rail has a way to the conversations: the side bar opens, at the head of the list.
    const history = part('conversations-toggle')!;
    expect(history.getAttribute('aria-label')).toBe('Your conversations');
    history.click();
    fixture.detectChanges(); // the list is on the screen before the focus goes to it
    await settle();
    expect(part('conversations')).not.toBeNull();
    expect(document.activeElement).toBe(page.querySelector('#aia-side-conversations'));
    toggle.click();
    await settle();
    expect(part('account')?.getAttribute('aria-label')).toBe(
      'Account: Analyst A, Analyst · Sell side',
    );

    // The account is a menu with sign-out.
    part('account')!.click();
    await settle();
    const signOut = document.querySelector<HTMLElement>('.aia-account-menu [data-testid="sign-out"]');
    expect(words(signOut)).toBe('Sign out');
    signOut!.click();
    http.expectOne({ method: 'DELETE', url: '/api/session' }).flush(null, {
      status: 204,
      statusText: 'No Content',
    });
    await settle();
    expect(router.url).toBe('/sign-in');
  });

  it('The chat view on a narrow window: the side bar is closed at the start, and a top bar opens it', async () => {
    narrow.next({ matches: true });
    await open('/chat');
    const menu = part('menu-toggle')!;
    expect(side()!.classList).toContain('mat-drawer-over');
    expect(side()!.classList).not.toContain('mat-drawer-opened');
    expect(menu.getAttribute('aria-expanded')).toBe('false');
    expect(menu.getAttribute('aria-controls')).toBe(side()!.id);
    expect(part('new-conversation-top')?.getAttribute('href')).toBe('#/chat');

    menu.click();
    await settle();
    expect(side()!.classList).toContain('mat-drawer-opened');
    expect(menu.getAttribute('aria-expanded')).toBe('true');
    expect(page.querySelector('mat-sidenav-container')?.classList).not.toContain('rail');

    // Escape closes it at once, also while the focus is still on the button.
    // The key stays free for the rest of the screen (core/read-keys.component.ts).
    const escape = new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true });
    menu.dispatchEvent(escape);
    expect(escape.defaultPrevented).toBeFalse();
    await settle();
    expect(side()!.classList).not.toContain('mat-drawer-opened');
    expect(menu.getAttribute('aria-expanded')).toBe('false');
    menu.click();
    await settle();
    expect(side()!.classList).toContain('mat-drawer-opened');

    // A link of the side bar closes it.
    await router.navigateByUrl(`/chat?conversation=${CONVERSATION_ID}`);
    await settle();
    expect(side()!.classList).not.toContain('mat-drawer-opened');
    expect(menu.getAttribute('aria-expanded')).toBe('false');
  });

  it('The chat view on a window of middle width: the panel keeps its place, and the side bar is a rail', async () => {
    const frame = TestBed.inject(ChatFrameService);
    const rail = () => page.querySelector('mat-sidenav-container')!.classList.contains('rail');
    middle.next({ matches: true });
    await open('/chat');
    expect(rail()).withContext('a screen with no panel').toBeFalse();
    frame.panelBeside = () => frame.panelOpen; // the chat screen shows a conversation
    fixture.detectChanges();
    expect(rail()).toBeTrue();
    // "Show the side bar": the two do not fit beside the thread, so the panel closes.
    part('side-toggle')!.click();
    await settle();
    expect([rail(), frame.sideOpen, frame.panelOpen]).toEqual([false, true, false]);
    frame.panelOpen = true;
    fixture.detectChanges();
    expect(rail()).toBeTrue();
    middle.next({ matches: false });
    fixture.detectChanges();
    expect(rail()).withContext('a wide window has room for both').toBeFalse();
    frame.panelBeside = null;
  });

  it('The control Skip: the first stop of the Tab key leads past the side bar', async () => {
    await open('/chat');
    const skip = part('skip')!;
    const stops = [...page.querySelectorAll<HTMLElement>('button, a[href], [tabindex="0"]')];
    expect(stops[0]).toBe(skip);
    expect(words(skip)).toBe('Skip to the screen');
    skip.click();
    const screen = page.querySelector('mat-sidenav-content')!;
    expect(document.activeElement).toBe(screen);
    expect(screen.contains(part('screen'))).toBeTrue();
    // The chat screen names its question box.
    const frame = TestBed.inject(ChatFrameService);
    const there = jasmine.createSpy('question box');
    frame.skipTo = there;
    fixture.detectChanges();
    expect(words(skip)).toBe('Skip to the question box');
    skip.click();
    expect(there).toHaveBeenCalledTimes(1);
    frame.skipTo = null;
  });

  it('The mark turns while a request runs: the mark of the side bar', async () => {
    await open('/chat');
    const runner = TestBed.inject(TurnRunnerService);
    const mark = page.querySelector('.side .logo')!;
    expect(mark.classList).not.toContain('mark-work');
    runner.running = 1;
    fixture.detectChanges();
    expect(mark.classList).toContain('mark-work');
    runner.running = 0;
    runner.ended.next();
    http.expectOne('/api/conversations').flush({ items: [conversation] });
    fixture.detectChanges();
    expect(mark.classList).not.toContain('mark-work');
    expect(mark.classList).withContext('it woke once, and does not wake again').not.toContain(
      'mark-in',
    );
  });

  // The switch waits while the classic view is switched off.
  (CLASSIC_VIEW ? it : xit)('The switch floats: it shows at the edge of the window, outside the header and the side bar', async () => {
    await router.navigateByUrl('/sign-in');
    await settle();
    expect(part('view-switch')).withContext('the sign-in screen').toBeNull();
    await open('/chat');
    const floats = (view: string) => {
      const tab = part('view-switch')!;
      expect(getComputedStyle(tab.parentElement!).position).withContext(view).toBe('fixed');
      expect(page.querySelector('header')?.contains(tab) ?? false).withContext(view).toBeFalse();
      expect(side()?.contains(tab) ?? false).withContext(view).toBeFalse();
    };
    floats('chat');
    const classic = [...part('view-switch')!.querySelectorAll('button')].find((button) =>
      button.textContent?.includes('Classic'),
    );
    classic!.click();
    await settle();
    expect(page.querySelector('header')).withContext('the classic view').not.toBeNull();
    floats('classic');
  });

  it('The credit line: a tab in the top right corner shows it, once, in both views', async () => {
    const floats = (place: string) => {
      const tabs = page.querySelectorAll<HTMLElement>('[data-testid="credit"]');
      expect(tabs.length).withContext(place).toBe(1);
      expect(words(tabs[0])).withContext(place).toBe(CREDIT);
      const host = getComputedStyle(tabs[0].parentElement!);
      expect([host.position, host.top, host.right]).withContext(place).toEqual([
        'fixed',
        '12px',
        '0px',
      ]);
      // It is no control: a click goes to what lies under it.
      expect(host.pointerEvents).withContext(place).toBe('none');
      expect(getComputedStyle(tabs[0]).writingMode).withContext(place).toBe('vertical-rl');
      for (const frame of [page.querySelector('footer'), page.querySelector('header'), side()]) {
        expect(frame?.contains(tabs[0]) ?? false).withContext(place).toBeFalse();
      }
    };
    expect(CREDIT).toMatch(/^POC by \S+( \S+)*$/);
    await router.navigateByUrl('/sign-in');
    await settle();
    floats('the sign-in screen');
    await open('/chat');
    floats('the chat view');
    TestBed.inject(ChatFrameService).sideOpen = false;
    fixture.detectChanges();
    floats('the chat view with the rail');
  });

  it('signs out from the side bar, and the sign-in screen has the header and the footer', async () => {
    await open('/chat');
    part('sign-out')!.click();
    http.expectOne({ method: 'DELETE', url: '/api/session' }).flush(null, {
      status: 204,
      statusText: 'No Content',
    });
    await settle();
    expect(router.url).toBe('/sign-in');
    expect(side()).toBeNull();
    expect(page.querySelector('header')).not.toBeNull();
    expect(page.querySelector('footer')).not.toBeNull();
  });

  it('says that the user is still signed in when sign-out fails', async () => {
    await open('/chat');
    part('sign-out')!.click();
    http
      .expectOne('/api/session')
      .flush(null, { status: 500, statusText: 'Internal Server Error' });
    await settle();
    expect(side()?.querySelector('[role="alert"]')?.textContent).toContain('still signed in');
    expect(router.url).toBe('/chat');
  });

  it('A list waits: the side bar says that the conversations load', async () => {
    const opened = router.navigateByUrl('/chat');
    await new Promise((resolve) => setTimeout(resolve));
    http.expectOne('/api/session').flush(session);
    await opened;
    await settle();
    expect(words(part('conversations-loading'))).toBe('Loading…');
    expect(part('conversations-loading')?.classList).toContain('aia-wait');
    expect(part('no-conversations')).toBeNull();

    http.expectOne('/api/conversations').flush({ items: [] });
    await settle();
    expect(part('conversations-loading')).toBeNull();
    expect(words(part('no-conversations'))).toBe('No earlier conversations.');
  });

  it('shows that sign-out waits: in the side bar, and on the account button of the rail', async () => {
    await open('/chat');
    part('sign-out')!.click();
    fixture.detectChanges();
    expect(part('sign-out')?.getAttribute('aria-busy')).toBe('true');
    expect(words(part('sign-out'))).toBe('Signing out…');
    TestBed.inject(ChatFrameService).sideOpen = false;
    fixture.detectChanges();
    expect(part('account')?.getAttribute('aria-busy')).toBe('true');

    http
      .expectOne({ method: 'DELETE', url: '/api/session' })
      .flush(null, { status: 500, statusText: 'Internal Server Error' });
    await settle();
    expect(part('account')?.getAttribute('aria-busy')).toBe('false');
  });

  it('keeps the state of the side bar, of the panel and of the motion in the browser', () => {
    const frame = TestBed.inject(ChatFrameService);
    expect([frame.sideOpen, frame.panelOpen, frame.motion]).toEqual([true, true, true]);
    frame.sideOpen = frame.panelOpen = frame.motion = false;
    expect(Object.entries(localStorage).filter(([name]) => name.startsWith('aia.chat.'))).toEqual(
      jasmine.arrayWithExactContents([
        ['aia.chat.side', 'closed'],
        ['aia.chat.panel', 'closed'],
        ['aia.chat.motion', 'off'],
      ]),
    );
    const again = TestBed.runInInjectionContext(() => new ChatFrameService());
    expect([again.sideOpen, again.panelOpen, again.motion]).toEqual([false, false, false]);
  });
});
