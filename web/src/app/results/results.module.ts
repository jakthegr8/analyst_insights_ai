import { CommonModule } from '@angular/common';
import { NgModule } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterModule } from '@angular/router';

import { AnswerModule } from '../shared/answer/answer.module';
import { AskedPanelModule } from '../shared/report-viewer/asked-panel.component';
import { GapComponent } from './gap.component';
import { ResultsDetailComponent } from './results-detail.component';
import { ResultsSeasonComponent } from './results-season.component';

/** The screen module of this folder, loaded by the route table. */
@NgModule({
  declarations: [GapComponent, ResultsDetailComponent, ResultsSeasonComponent],
  imports: [
    CommonModule,
    FormsModule,
    AnswerModule,
    AskedPanelModule,
    RouterModule.forChild([
      { path: '', component: ResultsSeasonComponent },
      { path: ':document_id', component: ResultsDetailComponent },
    ]),
  ],
})
export class ResultsModule {}
