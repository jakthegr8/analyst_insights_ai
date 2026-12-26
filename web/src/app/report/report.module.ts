import { CommonModule } from '@angular/common';
import { NgModule } from '@angular/core';
import { RouterModule } from '@angular/router';

import { AnswerModule } from '../shared/answer/answer.module';
import { AskedPanelModule } from '../shared/report-viewer/asked-panel.component';
import { ReportViewerModule } from '../shared/report-viewer/report-viewer.module';
import { ReportComponent } from './report.component';

/** The screen module of this folder, loaded by the route table. */
@NgModule({
  declarations: [ReportComponent],
  imports: [
    CommonModule,
    AnswerModule,
    AskedPanelModule,
    ReportViewerModule,
    RouterModule.forChild([{ path: '', component: ReportComponent }]),
  ],
})
export class ReportModule {}
