import { CommonModule } from '@angular/common';
import { Component, EventEmitter, Input, NgModule, Output, ViewChild } from '@angular/core';

import { Source, Suggestion } from '../../core/api.types';
import { AnswerModule } from '../answer/answer.module';
import { AskEvent } from '../answer/ask-box.component';
import { SourcesComponent } from '../answer/sources.component';
import { TurnPlace } from './turn-place';

/** The question box of a screen and the answer under it: the report and the coverage screen. */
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
  /** A line over the question. */
  @Input() note = '';
  @Output() readonly ask = new EventEmitter<AskEvent>();
  @Output() readonly openSource = new EventEmitter<Source>();
  @Output() readonly openReport = new EventEmitter<Source>();
  @Output() readonly askAllReports = new EventEmitter<void>();

  @ViewChild(SourcesComponent) private sources?: SourcesComponent;

  focusActive(): void {
    this.sources?.focusActive();
  }
}

@NgModule({
  declarations: [AskedPanelComponent],
  imports: [CommonModule, AnswerModule],
  exports: [AskedPanelComponent],
})
export class AskedPanelModule {}
