import { inject, Injectable } from '@angular/core';
import { NavigationEnd, Router } from '@angular/router';
import { filter } from 'rxjs';

import { CLASSIC_VIEW } from './classic-view';
import { keep, kept } from './kept';

/** The two views of the application: the screens with tabs, and the chat frame. */
export type View = 'classic' | 'chat';

/** The route of the ask screen of each view. */
const ASK: Record<View, string> = { classic: '/ask', chat: '/chat' };

/**
 * Which of the two views the user sees (docs/specs/09-web-ui.md, "The user chooses between two
 * views"). The browser keeps the choice. The address picks the view too: `#/chat` sets `chat`,
 * and `#/ask` sets `classic`. While `CLASSIC_VIEW` is false, the view is `chat` and `#/ask` leads
 * to `#/chat`.
 *
 * This service and `aia-view-switch` exist only while there are two views. The specification
 * lists what to delete when one view goes.
 */
@Injectable({ providedIn: 'root' })
export class ViewService {
  private readonly router = inject(Router);

  view: View = CLASSIC_VIEW && kept('view') !== 'chat' ? 'classic' : 'chat';

  constructor() {
    this.router.events.pipe(filter((event) => event instanceof NavigationEnd)).subscribe(() => {
      const screen = this.screen();
      if (screen === 'chat') this.set('chat');
      if (screen === 'ask') this.set('classic');
    });
  }

  /** The route of the ask screen of the view. */
  get askRoute(): string {
    return ASK[this.view];
  }

  set(view: View): void {
    this.view = view;
    keep('view', view);
  }

  /**
   * The switch "Classic / Chat". On an ask screen, the ask screen of the other view opens with
   * the same conversation. Every other screen stays, in the frame of the other view.
   */
  use(view: View): void {
    const screen = this.screen();
    if (screen === 'ask' || screen === 'chat') {
      const { queryParams } = this.router.parseUrl(this.router.url);
      void this.router.navigate([ASK[view]], { queryParams });
      return;
    }
    // The switch floats outside the two frames: it stays, and the focus with it.
    this.set(view);
  }

  /** The first part of the open address: `ask`, `chat`, `reports`, `coverage` or `sign-in`. */
  private screen(): string {
    const address = this.router.parseUrl(this.router.url).root.children['primary'];
    return address?.segments[0]?.path ?? '';
  }
}
