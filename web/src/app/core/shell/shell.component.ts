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
 * The shell: the outlet of the screens, and the frame around it. The classic view and the
 * sign-in screen have the header, who is signed in, the navigation and the footer. The chat
 * view has `aia-chat-frame`.
 */
@Component({
  selector: 'aia-shell',
  standalone: false,
  templateUrl: './shell.component.html',
  styleUrl: './shell.component.css',
})
export class ShellComponent {
  readonly session = inject(SessionService);
  private readonly view = inject(ViewService);
  private readonly router = inject(Router);

  readonly links = [
    { route: '/ask', text: 'Ask' },
    { route: '/reports', text: 'Reports' },
    { route: '/coverage', text: 'Coverage and ratings' },
    { route: '/results', text: 'Results' },
  ];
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
   * The frame around the screen. The sign-in screen has the header and the footer in both views.
   * `null`: the first screen of the chat view is not open yet, so no frame shows and none flashes.
   */
  get frame(): 'page' | 'chat' | null {
    if (this.view.view !== 'chat' || this.router.url.startsWith('/sign-in')) return 'page';
    return this.router.navigated ? 'chat' : null;
  }

  /** The chat screen fills the frame of the chat view and scrolls in itself. */
  get full(): boolean {
    return (
      this.frame === 'chat' && !this.session.failed && this.router.url.split('?')[0] === '/chat'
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
