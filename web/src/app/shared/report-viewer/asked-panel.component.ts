import { CommonModule } from '@angular/common';
import {
  Component,
  EventEmitter,
  Input,
  NgModule,
  Output,
  QueryList,
  ViewChild,
  ViewChildren,
} from '@angular/core';

import { Source, Suggestion } from '../../core/api.types';
import { ShownTurn } from '../../core/turn-runner.service';
import { AnswerModule } from '../answer/answer.module';
import { AskBoxComponent, AskEvent } from '../answer/ask-box.component';
import { SourcesComponent } from '../answer/sources.component';
import { TurnPlace } from './turn-place';

/** The question box of a screen and the answers under it: the report and the coverage screen. */
@Component({
  selector: 'aia-asked-panel',
  standalone: false,
  templateUrl: './asked-panel.component.html',
  styleUrls: ['./screen.css', './asked-panel.component.css'],
})
export class AskedPanelComponent {
  @Input({ required: true }) asked!: TurnPlace;
  @Input() placeholder = '';
  @Input() starters: Suggestion[] = [];
  @Input() activeSource: number | null = null;
  @Output() readonly activeSourceChange = new EventEmitter<number | null>();
  /** A line over a question on one report. */
  @Input() note = '';
  @Output() readonly ask = new EventEmitter<AskEvent>();
  @Output() readonly openSource = new EventEmitter<Source>();
  @Output() readonly openReport = new EventEmitter<Source>();
  /** The question to ask of all reports. */
  @Output() readonly askAllReports = new EventEmitter<string | null>();
  /** The user asks for the earlier questions again, after they could not be loaded. */
  @Output() readonly loadAgain = new EventEmitter<void>();

  /** The turn of the active source: the sources of each turn count from 1. */
  activeTurn: string | null = null;

  /** The older turns that the user opened. */
  readonly opened = new Set<string>();
  /** The turns whose sources and checks show. */
  readonly evidence = new Set<string>();

  @ViewChild(AskBoxComponent) private askBox?: AskBoxComponent;
  @ViewChildren(SourcesComponent) private sources?: QueryList<SourcesComponent>;

  /** The number of a source in the list was chosen, or the chosen one again: `null`. */
  mark(turnId: string, source: Source | null): void {
    this.activeTurn = turnId;
    this.activeSourceChange.emit(source?.no ?? null);
  }

  /** The newest answer shows. An older one shows its question, until the user opens it. */
  isOpen(turn: ShownTurn, newest: boolean): boolean {
    return newest || this.staysOpen(turn) || this.opened.has(turn.turn_id);
  }

  /** An answer that runs, and one that failed: it offers "Ask again". */
  staysOpen({ status }: ShownTurn): boolean {
    return status === 'running' || status === 'failed';
  }

  toggle(turns: Set<string>, turnId: string): void {
    if (!turns.delete(turnId)) turns.add(turnId);
  }

  /** A citation. A screen that shows the source in the list calls `focusActive`. */
  cite(turn: ShownTurn, source: Source): void {
    this.activeTurn = turn.turn_id;
    this.openSource.emit(source);
  }

  /** The Stop control leaves the screen: the focus goes to the question box. */
  stop(): void {
    this.asked.stop();
    this.askBox?.box.nativeElement.focus();
  }

  /** One list at most has an active source. */
  focusActive(): void {
    if (this.activeTurn) this.evidence.add(this.activeTurn);
    this.sources?.forEach((list) => list.focusActive());
  }
}

@NgModule({
  declarations: [AskedPanelComponent],
  imports: [CommonModule, AnswerModule],
  exports: [AskedPanelComponent],
})
export class AskedPanelModule {}
