import { BreakpointObserver } from '@angular/cdk/layout';
import {
  Component,
  EventEmitter,
  inject,
  Input,
  OnChanges,
  Output,
  SimpleChanges,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { NavigationEnd, NavigationSkipped, Router } from '@angular/router';
import { filter } from 'rxjs';

import { User } from '../api.types';
import { ConversationListService } from '../conversation-list.service';
import { CREDIT } from '../credit';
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
  readonly runner = inject(TurnRunnerService);
  readonly frame = inject(ChatFrameService);

  readonly mark = MARK;
  readonly icons = ICONS;
  readonly credit = CREDIT;
  readonly links = [
    { route: '/chat', text: 'Ask', icon: ICONS.chat },
    { route: '/reports', text: 'Reports', icon: ICONS.search },
    { route: '/coverage', text: 'Coverage and ratings', icon: ICONS.list },
  ];

  /** The window is narrow: the side bar lies over the screen and is closed at the start. */
  narrow = false;
  /** The side bar of a narrow window is open. */
  menuOpen = false;
  /** The mark woke once. It does not wake again when a request ends. */
  woke = false;

  constructor() {
    inject(BreakpointObserver)
      .observe('(max-width: 900px)')
      .pipe(takeUntilDestroyed())
      .subscribe(({ matches }) => (this.narrow = matches));
    // A link of the side bar was used: the side bar of a narrow window closes.
    inject(Router)
      .events.pipe(
        filter((event) => event instanceof NavigationEnd || event instanceof NavigationSkipped),
        takeUntilDestroyed(),
      )
      .subscribe(() => (this.menuOpen = false));
    // A turn of any screen ended: its conversation is new in the list, or has a new place.
    this.runner.ended.pipe(takeUntilDestroyed()).subscribe(() => {
      this.woke = true;
      if (this.on) this.read();
    });
  }

  /** The side bar shows icons only. */
  get rail(): boolean {
    return this.on && !this.narrow && !this.frame.sideOpen;
  }

  ngOnChanges(changes: SimpleChanges): void {
    if (changes['on'] && this.on) this.read();
  }

  toggle(): void {
    if (this.narrow) this.menuOpen = false;
    else this.frame.sideOpen = !this.frame.sideOpen;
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
