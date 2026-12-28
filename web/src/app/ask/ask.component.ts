import { Component, inject, OnInit, QueryList, ViewChild, ViewChildren } from '@angular/core';

import { Source } from '../core/api.types';
import { Pages } from '../core/pager.component';
import { SessionService } from '../core/session.service';
import { ShownTurn } from '../core/turn-runner.service';
import { AskBoxComponent } from '../shared/answer/ask-box.component';
import { Conversation } from '../shared/answer/conversation';
import { SourcesComponent } from '../shared/answer/sources.component';
import { TurnComponent } from '../shared/answer/turn.component';

/** The screen "Ask and answer" of the classic view (docs/specs/09-web-ui.md). */
@Component({
  selector: 'aia-ask',
  standalone: false,
  templateUrl: './ask.component.html',
  styleUrl: './ask.component.css',
})
export class AskComponent implements OnInit {
  readonly session = inject(SessionService);
  /** The turns, the scope and the list. The chat screen shows the same in another layout. */
  readonly talk = new Conversation();
  /** The earlier conversations show 10 a page, the newest first. */
  readonly conversationPages = new Pages(10);

  @ViewChild(AskBoxComponent, { static: true }) box!: AskBoxComponent;
  @ViewChild(SourcesComponent) sourcesPanel?: SourcesComponent;
  @ViewChildren(TurnComponent) private answers?: QueryList<TurnComponent>;

  ngOnInit(): void {
    this.talk.start(this.box);
  }

  /** A number in the source list: its sentences are marked, and the first one shows. */
  chooseSource(turn: ShownTurn, source: Source | null): void {
    this.talk.select(turn, source);
    this.answers?.find((answer) => answer.turn.turn_id === turn.turn_id)?.showCited();
  }

  openSource(turn: ShownTurn, source: Source): void {
    this.talk.select(turn, source);
    this.sourcesPanel?.focusActive();
  }
}
