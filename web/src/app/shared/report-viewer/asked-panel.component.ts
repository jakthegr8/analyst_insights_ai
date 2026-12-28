import { CommonModule } from '@angular/common';
import {
  Component,
  EventEmitter,
  Input,
  NgModule,
  Output,
  QueryList,
  ViewChildren,
} from '@angular/core';

import { Source, Suggestion } from '../../core/api.types';
import { AnswerModule } from '../answer/answer.module';
import { AskEvent } from '../answer/ask-box.component';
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

  @ViewChildren(SourcesComponent) private sources?: QueryList<SourcesComponent>;

  /** The number of a source in the list was chosen, or the chosen one again: `null`. */
  mark(turnId: string, source: Source | null): void {
    this.activeTurn = turnId;
    this.activeSourceChange.emit(source?.no ?? null);
  }

  /** One list at most has an active source. */
  focusActive(): void {
    this.sources?.forEach((list) => list.focusActive());
  }
}

@NgModule({
  declarations: [AskedPanelComponent],
  imports: [CommonModule, AnswerModule],
  exports: [AskedPanelComponent],
})
export class AskedPanelModule {}
