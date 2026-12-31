import { BreakpointObserver } from '@angular/cdk/layout';
import {
  Component,
  ElementRef,
  EventEmitter,
  inject,
  Input,
  OnChanges,
  Output,
  SimpleChanges,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { NavigationCancel, NavigationEnd, NavigationSkipped, Router } from '@angular/router';
import { filter } from 'rxjs';

import { ConversationSummary, User } from '../api.types';
import { ConversationListService } from '../conversation-list.service';
import { Pages } from '../pager.component';
import { SessionService } from '../session.service';
import { TurnRunnerService } from '../turn-runner.service';
import { ChatFrameService } from './chat-frame.service';
import { ICONS, MARK } from './icons';

const ROLES: Record<User['role'], string> = {
  analyst: 'Analyst',
  editorial: 'Editorial',
  compliance_officer: 'Compliance officer',
  sales: 'Sales',
  marketing: 'Marketing',
  trading: 'Trading',
  administrator: 'Administrator',
};
const SIDES: Record<User['side'], string> = { buy: 'Buy side', sell: 'Sell side', none: '' };

/**
 * The frame of the chat view (docs/specs/09-web-ui.md, "The chat view has a frame of its own"):
 * a side bar with the screens, the conversations and the account, which closes to a rail of
 * icons. On a narrow window the side bar lies over the screen, behind a button of a top bar.
 *
 * The shell puts the screen of the route into this component. While `on` is false, this
 * component is only a block around the screen, and the shell draws the header and the footer.
 */
@Component({
  selector: 'aia-chat-frame',
  standalone: false,
  templateUrl: './chat-frame.component.html',
  styleUrls: ['./chat-frame.component.css', './mark.css'],
})
export class ChatFrameComponent implements OnChanges {
  /** The chat view is on, and a screen other than sign-in is open. */
  @Input() on = false;
  /** The call that signs out has not ended. */
  @Input() signingOut = false;
  @Input() signOutFailed = false;
  @Output() readonly signOut = new EventEmitter<void>();

  readonly session = inject(SessionService);
  readonly list = inject(ConversationListService);
  /** The side bar shows 20 conversations a page, the newest first. */
  readonly conversationPages = new Pages(20);
  /** The words that the titles of the list must hold. */
  words = '';
  readonly runner = inject(TurnRunnerService);
  readonly frame = inject(ChatFrameService);

  readonly mark = MARK;
  readonly icons = ICONS;
  readonly links = [
    { route: '/chat', text: 'Ask', icon: ICONS.chat },
    { route: '/reports', text: 'Reports', icon: ICONS.search },
    { route: '/coverage', text: 'Coverage and ratings', icon: ICONS.list },
    { route: '/results', text: 'Results', icon: ICONS.bars },
    { route: '/notes', text: 'My notes', icon: ICONS.note },
  ];

  /** With the notes off, the server has none and the menu does not name them. */
  shows(route: string): boolean {
    return route !== '/notes' || this.session.notes !== 'off';
  }

  /** The window is narrow: the side bar lies over the screen and is closed at the start. */
  narrow = false;
  /** The window is of middle width or less: no room for the side bar beside a panel. */
  middle = false;
  /** The side bar of a narrow window is open. */
  menuOpen = false;
  /** The mark woke once. It does not wake again when a request ends. */
  woke = false;
  /** The conversation of the address: its line of the list is the current one. */
  conversationId: string | null = null;

  private readonly host: ElementRef<HTMLElement> = inject(ElementRef);

  constructor() {
    const widths = inject(BreakpointObserver);
    widths
      .observe('(max-width: 900px)')
      .pipe(takeUntilDestroyed())
      .subscribe(({ matches }) => (this.narrow = matches));
    widths
      .observe('(max-width: 1200px)')
      .pipe(takeUntilDestroyed())
      .subscribe(({ matches }) => (this.middle = matches));
    // A link of the side bar was used: the side bar of a narrow window closes.
    const router = inject(Router);
    router.events
      .pipe(
        // A screen that changes the address while it opens ends the navigation with a cancel.
        filter(
          (event) =>
            event instanceof NavigationEnd ||
            event instanceof NavigationSkipped ||
            event instanceof NavigationCancel,
        ),
        takeUntilDestroyed(),
      )
      .subscribe(() => {
        this.menuOpen = false;
        this.conversationId = router.parseUrl(router.url).queryParamMap.get('conversation');
      });
    // A turn of any screen ended: its conversation is new in the list, or has a new place.
    this.runner.ended.pipe(takeUntilDestroyed()).subscribe(() => {
      this.woke = true;
      if (this.on) this.read();
    });
  }

  /**
   * From 901 to 1,200 pixels the side bar and the panel of the chat screen do not fit beside
   * the thread. The panel stays, and the side bar is a rail.
   */
  get squeezed(): boolean {
    return this.middle && !!this.frame.panelBeside?.();
  }

  /** The side bar shows icons only. */
  get rail(): boolean {
    return this.on && !this.narrow && (!this.frame.sideOpen || this.squeezed);
  }

  ngOnChanges(changes: SimpleChanges): void {
    if (changes['on'] && this.on) this.read();
    if (!this.on) this.words = ''; // the next user must not see them
  }

  /** The conversations whose title holds each of the words. */
  get found(): ConversationSummary[] | null {
    const words = this.words.toLowerCase().split(/\s+/).filter(Boolean);
    if (!words.length) return this.list.items;
    return (
      this.list.items?.filter(({ title }) =>
        words.every((word) => title.toLowerCase().includes(word)),
      ) ?? null
    );
  }

  /** Not `menuOpen = false` in the template: that gives `false`, and Angular then stops the key. */
  closeMenu(): void {
    this.menuOpen = false;
  }

  toggle(): void {
    if (this.narrow) this.menuOpen = false;
    else if (this.squeezed) {
      // One of the two: the side bar opens, and the panel closes.
      this.frame.panelOpen = false;
      this.frame.sideOpen = true;
    } else this.frame.sideOpen = !this.frame.sideOpen;
  }

  /** The control of the rail for the conversations: the side bar opens, at the head of the list. */
  showConversations(): void {
    this.toggle();
    // After the list is on the screen. The control itself is gone with the rail.
    setTimeout(() => this.host.nativeElement.querySelector<HTMLElement>('.conversations h2')?.focus());
  }

  /** The control "Skip": to the place that the screen names, or else to the screen. */
  skip(screen: HTMLElement): void {
    if (this.frame.skipTo) this.frame.skipTo();
    else screen.focus();
  }

  /** "Analyst · Sell side": the role of the user, and the side when there is one. */
  about(user: User): string {
    return [ROLES[user.role], SIDES[user.side]].filter(Boolean).join(' · ');
  }

  wake(event: AnimationEvent): void {
    if (event.animationName.endsWith('mark-breathe')) this.woke = true;
  }

  /** The side bar shows the last list when this call fails. */
  private read(): void {
    this.list.read().subscribe({ error: () => undefined });
  }
}
