import { Component, inject } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import {
  NavigationCancel,
  NavigationError,
  RouteConfigLoadEnd,
  RouteConfigLoadStart,
  Router,
} from '@angular/router';
import { NgxUiLoaderService } from 'ngx-ui-loader';
import { finalize } from 'rxjs';

import { CREDIT } from '../credit';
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
  ];
  readonly sides = { buy: 'Buy side', sell: 'Sell side', none: '' };
  readonly credit = CREDIT;
  signingOut = false;
  signOutFailed = false;

  constructor() {
    const loader = inject(NgxUiLoaderService);
    // The code of a screen comes at its first opening: the loader shows that wait.
    this.router.events.pipe(takeUntilDestroyed()).subscribe((event) => {
      if (event instanceof RouteConfigLoadStart) {
        loader.start('screen');
      } else if (
        event instanceof RouteConfigLoadEnd ||
        event instanceof NavigationCancel ||
        event instanceof NavigationError
      ) {
        loader.stop('screen');
      }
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
