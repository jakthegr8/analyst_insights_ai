import { Component, inject } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import {
  NavigationCancel,
  NavigationEnd,
  NavigationError,
  NavigationStart,
  RouteConfigLoadEnd,
  RouteConfigLoadStart,
  Router,
} from '@angular/router';
import { NgxUiLoaderService } from 'ngx-ui-loader';
import { finalize } from 'rxjs';

import { CLASSIC_VIEW } from '../classic-view';
import { SessionService } from '../session.service';
import { ViewService } from '../view.service';

/**
 * The shell: the outlet of the screens, and the frame around it. The chat screen has
 * `aia-chat-frame`. Every other screen has the header, who is signed in, the menu and the footer.
 */
@Component({
  selector: 'aia-shell',
  standalone: false,
  templateUrl: './shell.component.html',
  styleUrl: './shell.component.css',
})
export class ShellComponent {
  readonly session = inject(SessionService);
  readonly view = inject(ViewService);
  private readonly router = inject(Router);

  readonly links = [
    { route: '/reports', text: 'Reports' },
    { route: '/coverage', text: 'Coverage and ratings' },
    { route: '/results', text: 'Results' },
    { route: '/notes', text: 'My notes' },
  ];
  /** The topic in the search field of the header. */
  topic = '';
  /** The switch shows only while there are two views. */
  readonly twoViews = CLASSIC_VIEW;
  readonly sides = { buy: 'Buy side', sell: 'Sell side', none: '' };
  signingOut = false;
  signOutFailed = false;

  constructor() {
    const loader = inject(NgxUiLoaderService);
    let navigating = false;
    let waiting = false;
    // The loader shows while a navigation waits for the code of a screen. The router fetches the
    // code of the other screens ahead, outside a navigation: that load starts no loader. The end
    // of the navigation stops a loader that still shows, so that none stays on the page.
    // shortcut: a screen that is opened while its code is still on its way has no loader for
    // that wait, because the router starts no load for it. Show one when users of a slow line
    // report a click that seems to do nothing.
    this.router.events.pipe(takeUntilDestroyed()).subscribe((event) => {
      const ended =
        event instanceof NavigationEnd ||
        event instanceof NavigationCancel ||
        event instanceof NavigationError;
      if (event instanceof NavigationStart) {
        navigating = true;
      } else if (event instanceof RouteConfigLoadStart && navigating) {
        waiting = true;
        loader.start('screen');
      } else if (waiting && (ended || event instanceof RouteConfigLoadEnd)) {
        waiting = false;
        loader.stop('screen');
      }
      if (ended) navigating = false;
    });
  }

  /**
   * The frame around the screen: the side bar for the chat screen, the header for the others.
   * `null`: the first screen of the chat view is not open yet, so no frame shows and none flashes.
   * A screen with the header shows it at once: a header that comes later moves the screen down.
   */
  get frame(): 'page' | 'chat' | null {
    if (this.view.view !== 'chat') return 'page';
    if (!this.router.navigated) return this.path === '/sign-in' || this.section ? 'page' : null;
    return this.path === '/chat' ? 'chat' : 'page';
  }

  /** The router knows no address before the first screen opens: the address bar has it. */
  private get path(): string {
    return (this.router.navigated ? this.router.url : location.hash.slice(1)).split('?')[0];
  }

  /** The screen of the menu that the open address belongs to: the breadcrumb names it. */
  get section(): { route: string; text: string } | undefined {
    return this.links.find(({ route }) => this.path === route || this.path.startsWith(route + '/'));
  }

  /** The open address is that screen itself, and not a report or a company of it. */
  get onSection(): boolean {
    return this.path === this.section?.route;
  }

  /** With the notes off, the server has none and the menu does not name them. */
  shows(route: string): boolean {
    return route !== '/notes' || this.session.notes !== 'off';
  }

  /** The search of the header: the screen "Reports" searches the topic. */
  search(): void {
    const topic = this.topic.trim();
    if (!topic) return;
    this.topic = '';
    // The user typed in a field and reads what comes: no ring around the whole screen.
    document.documentElement.dataset['noRing'] = '';
    // "reload": the user can be on that screen already.
    void this.router.navigate(['/reports'], { state: { topic }, onSameUrlNavigation: 'reload' });
  }

  /** The chat screen fills the frame of the chat view and scrolls in itself. */
  get full(): boolean {
    return (
      this.frame === 'chat' && !this.session.failed && this.path === '/chat'
    );
  }

  signOut(): void {
    if (this.signingOut) return;
    this.signingOut = true;
    this.signOutFailed = false;
    this.session
      .signOut()
      .pipe(finalize(() => (this.signingOut = false)))
      .subscribe({
        next: () => void this.router.navigateByUrl('/sign-in'),
        error: () => (this.signOutFailed = true),
      });
  }

  reload(): void {
    location.reload();
  }
}
