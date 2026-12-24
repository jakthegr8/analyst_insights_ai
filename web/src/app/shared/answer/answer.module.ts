import { CommonModule } from '@angular/common';
import { NgModule } from '@angular/core';
import { FormsModule } from '@angular/forms';

import { PagerModule } from '../../core/pager.component';
import { AskBoxComponent } from './ask-box.component';
import { ChecksComponent } from './checks.component';
import { SourcesComponent } from './sources.component';
import { SuggestionsComponent } from './suggestions.component';
import { TurnComponent } from './turn.component';
import { UtcPipe } from './utc.pipe';
import { MicComponent, ReadAloudComponent } from './voice.components';

const PARTS = [
  AskBoxComponent,
  TurnComponent,
  SourcesComponent,
  ChecksComponent,
  SuggestionsComponent,
  MicComponent,
  ReadAloudComponent,
  UtcPipe,
];

/**
 * The parts of an answer that every screen with a question box uses
 * (docs/specs/09-web-ui.md, "Shared parts"). Session S7 builds them; session S8 imports
 * this module and changes nothing in this folder.
 */
@NgModule({
  declarations: PARTS,
  imports: [CommonModule, FormsModule],
  // The page buttons of a list: every screen with a list has them.
  exports: [...PARTS, PagerModule],
})
export class AnswerModule {}
