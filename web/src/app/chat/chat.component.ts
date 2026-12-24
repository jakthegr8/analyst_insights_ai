import { BreakpointObserver } from '@angular/cdk/layout';
import { AfterViewChecked, Component, ElementRef, inject, OnInit, ViewChild } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { ActivatedRoute } from '@angular/router';
import { skip } from 'rxjs';

import { Source } from '../core/api.types';
import { ChatFrameService } from '../core/chat-frame/chat-frame.service';
import { ICONS, MARK } from '../core/chat-frame/icons';
import { SessionService } from '../core/session.service';
import { ShownTurn } from '../core/turn-runner.service';
import { AskBoxComponent } from '../shared/answer/ask-box.component';
import { Conversation } from '../shared/answer/conversation';
import { SourcesComponent } from '../shared/answer/sources.component';

/**
 * The ask screen of the chat view (docs/specs/09-web-ui.md, "The chat screen shows a
 * conversation as a thread"): the thread with the oldest turn first, the question box under it,
 * and a panel with the sources and the checks of one turn. It shows the same conversation as
 * the ask screen of the classic view, from the same class.
 */
@Component({
  selector: 'aia-chat',
  standalone: false,
  templateUrl: './chat.component.html',
  styleUrls: ['./chat.component.css', '../core/chat-frame/mark.css'],
})
export class ChatComponent implements OnInit, AfterViewChecked {
  readonly session = inject(SessionService);
  readonly frame = inject(ChatFrameService);
  readonly talk = new Conversation();

  readonly mark = MARK;
  readonly icons = ICONS;

  /** The window is too narrow for the panel beside the thread: the panel lies over the thread. */
  over = false;
  /** The panel that lies over the thread is open. It is closed at the start. */
  private overOpen = false;

  @ViewChild(AskBoxComponent, { static: true }) box!: AskBoxComponent;
  @ViewChild(SourcesComponent) private sources?: SourcesComponent;
  @ViewChild('scroller') private scroller?: ElementRef<HTMLElement>;

  private readonly host: ElementRef<HTMLElement> = inject(ElementRef);
  private readonly route = inject(ActivatedRoute);
  /** The control that opened the panel. The focus goes back to it when the panel closes. */
  private opener: HTMLElement | null = null;
  private order: { from: ShownTurn[]; turns: ShownTurn[] } = { from: [], turns: [] };
  private newest?: string;

  constructor() {
    inject(BreakpointObserver)
      .observe('(max-width: 1200px)')
      .pipe(takeUntilDestroyed())
      .subscribe(({ matches }) => (this.over = matches));
    // "New conversation" of the side bar takes the conversation out of the address.
    this.route.queryParamMap.pipe(skip(1), takeUntilDestroyed()).subscribe((query) => {
      if (!query.get('conversation')) this.box.box.nativeElement.focus();
    });
  }

  ngOnInit(): void {
    this.talk.start(this.box);
  }

  /** A new turn, or another conversation: the thread shows its end. */
  ngAfterViewChecked(): void {
    const newest = this.talk.turns[0]?.turn_id;
    if (newest === this.newest) return;
    this.newest = newest;
    // The thread is laid from its lower end, so 0 is the end.
    if (this.scroller) this.scroller.nativeElement.scrollTop = 0;
  }

  /** The turns with the oldest first. */
  get thread(): ShownTurn[] {
    if (this.order.from !== this.talk.turns) {
      this.order = { from: this.talk.turns, turns: [...this.talk.turns].reverse() };
    }
    return this.order.turns;
  }

  /** The first question names the conversation. */
  get title(): string {
    return this.asked(this.talk.turns.at(-1));
  }

  get panelOpen(): boolean {
    return !!this.talk.turns.length && (this.over ? this.overOpen : this.frame.panelOpen);
  }

  asked(turn: ShownTurn | undefined): string {
    return turn?.question ?? `Summary of the report ${turn?.scope?.document_id ?? ''}`;
  }

  /** A citation: the panel shows the sources of its turn, and the focus goes to the source. */
  openSource(turn: ShownTurn, source: Source): void {
    this.talk.select(turn, source);
    this.setPanel(true, undefined, false);
    this.sources?.focusActive();
  }

  /** The control "Sources and checks" of a turn opens the panel for it, and closes it again. */
  showPanel(turn: ShownTurn, control: HTMLElement): void {
    if (this.panelOpen && this.talk.selectedId === turn.turn_id) return this.setPanel(false);
    this.talk.select(turn);
    this.setPanel(true, control);
  }

  /**
   * Opens or closes the panel. The focus goes to the control that closes the panel, and back
   * to the control that opened it. `from`: that control, when it is not the one with the focus.
   */
  setPanel(open: boolean, from?: HTMLElement, focus = true): void {
    if (open) this.opener = from ?? (document.activeElement as HTMLElement | null);
    if (open === this.panelOpen) return;
    if (this.over) this.overOpen = open;
    else this.frame.panelOpen = open;
    if (!focus) return;
    // After the change is on the screen: each state has its own control.
    setTimeout(() => {
      // The toggle of the closed panel is gone, and a click gives no focus in every browser.
      const there = this.opener?.isConnected && this.opener !== document.body;
      const back = !open && there ? this.opener : null;
      const toggle = '[data-testid="panel-toggle"]';
      (back ?? this.host.nativeElement.querySelector<HTMLElement>(toggle))?.focus();
    });
  }
}
