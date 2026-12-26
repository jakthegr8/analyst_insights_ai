import { CommonModule } from '@angular/common';
import { NgModule } from '@angular/core';
import { FormsModule } from '@angular/forms';

import { InViewModule } from '../../core/in-view.directive';
import { PagerModule } from '../../core/pager.component';
import { AskBoxComponent } from './ask-box.component';
import { BriefComponent } from './brief.component';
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
  BriefComponent,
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
  imports: [CommonModule, FormsModule, InViewModule],
  // The page buttons of a list, and the part that keeps a change in view: every screen has them.
  exports: [...PARTS, InViewModule, PagerModule],
})
export class AnswerModule {}
