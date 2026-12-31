import { BreakpointObserver } from '@angular/cdk/layout';
import {
  AfterViewChecked,
  Component,
  DestroyRef,
  ElementRef,
  inject,
  OnInit,
  QueryList,
  ViewChild,
  ViewChildren,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { Title } from '@angular/platform-browser';
import { ActivatedRoute } from '@angular/router';

import { AnswerFrom, Source } from '../core/api.types';
import { ChatFrameService } from '../core/chat-frame/chat-frame.service';
import { ICONS, MARK } from '../core/chat-frame/icons';
import { DraftService } from '../core/draft.service';
import { SessionService } from '../core/session.service';
import { SingleKeysService } from '../core/single-keys.service';
import { ShownTurn } from '../core/turn-runner.service';
import { AskBoxComponent } from '../shared/answer/ask-box.component';
import { checkSummary } from '../shared/answer/checks.component';
import { Conversation } from '../shared/answer/conversation';
import { SourcesComponent } from '../shared/answer/sources.component';
import { citesNote, givesFirmView, TurnComponent } from '../shared/answer/turn.component';

/** The title of a tab with no conversation, as `index.html` has it. */
const APPLICATION = 'Analyst Insights AI';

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
  styleUrls: [
    './chat.component.css',
    '../core/chat-frame/mark.css',
    '../shared/answer/citation.css',
  ],
})
export class ChatComponent implements OnInit, AfterViewChecked {
  readonly session = inject(SessionService);
  readonly frame = inject(ChatFrameService);
  readonly keys = inject(SingleKeysService);
  readonly talk = new Conversation();

  readonly mark = MARK;
  readonly icons = ICONS;
  readonly summary = checkSummary;
  readonly answerFrom: { value: AnswerFrom; text: string }[] = [
    { value: 'reports', text: 'Reports' },
    { value: 'notes', text: 'My notes' },
    { value: 'both', text: 'Both' },
  ];

  /** The window is too narrow for the panel beside the thread: the panel lies over the thread. */
  over = false;
  /** The explainer of the panel shows. */
  help = false;
  /** The same text shows on the empty screen. */
  firstHelp = false;
  /** The panel comes with the first question at once. It slides only when the user moves it. */
  still = true;
  /** The panel that lies over the thread is open. It is closed at the start. */
  private overOpen = false;

  @ViewChild(AskBoxComponent, { static: true }) box!: AskBoxComponent;
  @ViewChild(SourcesComponent) private sources?: SourcesComponent;
  @ViewChildren(TurnComponent) private answers?: QueryList<TurnComponent>;
  @ViewChild('scroller') private scroller?: ElementRef<HTMLElement>;

  private readonly host: ElementRef<HTMLElement> = inject(ElementRef);
  private readonly draft = inject(DraftService);
  private readonly route = inject(ActivatedRoute);
  private readonly tab = inject(Title);
  private readonly destroyed = inject(DestroyRef);
  /** The control that opened the panel. The focus goes back to it when the panel closes. */
  private opener: HTMLElement | null = null;
  private order: { from: ShownTurn[]; turns: ShownTurn[] } = { from: [], turns: [] };
  private newest?: string;
  /** The title that the tab shows. `null`: the tab still has the title of the screen before. */
  private tabTitle: string | null = null;

  constructor() {
    inject(BreakpointObserver)
      .observe('(max-width: 900px)')
      .pipe(takeUntilDestroyed())
      .subscribe(({ matches }) => {
        this.over = matches;
        // The panel of a narrow window starts closed: no sentence stays marked for it.
        if (matches && !this.overOpen) this.talk.activeSource = null;
      });
    // The frame keeps room for the panel, and its "Skip" control leads to the question box.
    this.frame.panelBeside = () => this.panelOpen && !this.over;
    this.frame.skipTo = () => this.box.box.nativeElement.focus();
    this.destroyed.onDestroy(() => {
      this.frame.panelBeside = null;
      this.frame.skipTo = null;
      this.tab.setTitle(APPLICATION);
      this.draft.keep(this.box.text);
    });
  }

  ngOnInit(): void {
    this.box.text = this.draft.read();
    this.talk.start(this.box);
    // An address with no conversation, at the start or after "New conversation" of the side
    // bar: the empty screen shows, and the user can type at once.
    this.route.queryParamMap.pipe(takeUntilDestroyed(this.destroyed)).subscribe((query) => {
      if (query.get('conversation')) return;
      this.still = true;
      this.box.box.nativeElement.focus();
    });
  }

  ngAfterViewChecked(): void {
    const title = this.title;
    if (title !== this.tabTitle) {
      this.tabTitle = title;
      this.tab.setTitle(`${title || 'Ask'} · ${APPLICATION}`);
    }
    const newest = this.talk.turns[0]?.turn_id;
    if (newest === this.newest) return;
    this.newest = newest;
    this.showStart();
  }

  /** The turns with the oldest first. */
  get thread(): ShownTurn[] {
    if (this.order.from !== this.talk.turns) {
      this.order = { from: this.talk.turns, turns: [...this.talk.turns].reverse() };
    }
    return this.order.turns;
  }

  /** The first turn with a firm view: the line on that view shows there, and not in each turn. */
  get firmTurn(): string | undefined {
    return this.thread.find(givesFirmView)?.turn_id;
  }

  /** The first question names the conversation, as in the list of the side bar. */
  get title(): string {
    const turns = this.thread;
    const first = turns.find(({ question }) => question) ?? turns[0];
    if (!first) return '';
    const report = first.question && first.scope ? this.reportName(first.scope.document_id) : '';
    return report ? `${report}: ${first.question}` : this.asked(first);
  }

  get panelOpen(): boolean {
    return !!this.talk.turns.length && (this.over ? this.overOpen : this.frame.panelOpen);
  }

  asked(turn: ShownTurn | undefined): string {
    const report = turn?.scope ? this.reportName(turn.scope.document_id) : '';
    return turn?.question ?? `Summary of the report ${report}`;
  }

  /** The title of a report, from a source of the conversation that cites it. Else its number. */
  reportName(documentId: string): string {
    for (const turn of this.talk.turns) {
      const source = turn.sources.find((item) => item.document_id === documentId && item.title);
      if (source?.title) return source.title;
    }
    return documentId;
  }

  /** The answer cites a note, and the user may keep a model of its figures. */
  givesFigures(turn: ShownTurn): boolean {
    return this.session.notes === 'own' && turn.blocks.some((block) => citesNote(turn, block));
  }

  /** Why the panel lists no source: a list of reports, a search that found too little, or none. */
  noSources(turn: ShownTurn): string {
    if (turn.blocks.some((block) => block.report_hit)) {
      return 'The answer lists the reports themselves, so no source is listed.';
    }
    if (turn.checks?.evidence_gate && (turn.evidence_from ?? 'reports') !== 'reports') {
      return 'Your notes were searched. Too little evidence was found, so no source is listed.';
    }
    return turn.checks?.evidence_gate
      ? 'The reports were searched. Too little evidence was found, so no source is listed.'
      : 'No report was read for this question.';
  }

  /** A citation: the panel shows the sources of its turn, and the focus goes to the source. */
  openSource(turn: ShownTurn, source: Source): void {
    this.talk.select(turn, source);
    this.setPanel(true, undefined, false);
    this.sources?.focusActive();
  }

  /** A number in the source list: its sentences are marked, and the first one shows. */
  chooseSource(turn: ShownTurn, source: Source | null): void {
    this.talk.select(turn, source);
    this.answers?.find((answer) => answer.turn.turn_id === turn.turn_id)?.showCited();
  }

  /** Escape on a source: the focus goes back to the first sentence that cites it. */
  backToSentence(turn: ShownTurn, source: Source): void {
    this.answers
      ?.find((answer) => answer.turn.turn_id === turn.turn_id)
      ?.focusCitation(source.no);
  }

  /** The line with the result of the checks leads to the checks. */
  toChecks(): void {
    const checks = this.host.nativeElement.querySelector<HTMLElement>('aia-checks');
    checks?.scrollIntoView({ block: 'start' });
    checks?.focus({ preventScroll: true });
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
    this.still = false;
    if (this.over) this.overOpen = open;
    else this.frame.panelOpen = open;
    // A chosen source shows in the panel: with no panel, no sentence stays marked.
    if (!open) this.talk.activeSource = null;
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

  /**
   * A new turn, or another conversation: the question stands at the upper end of the thread,
   * and its answer grows under it. After Back from a report, the turn that the user left shows.
   */
  private showStart(): void {
    const scroller = this.scroller?.nativeElement;
    if (!scroller) return;
    const back = this.talk.activeSource !== null;
    const id = (back ? this.talk.selectedId : this.newest) ?? '';
    const turn = scroller.querySelector<HTMLElement>(`[data-turn="${CSS.escape(id)}"]`);
    if (!turn) return;
    const top = turn.getBoundingClientRect().top - scroller.getBoundingClientRect().top;
    // 28 pixels: the room above the first turn of the thread.
    scroller.scrollTop += top - 28;
    if (back) this.sources?.focusActive();
  }
}
