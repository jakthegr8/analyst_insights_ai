import { CommonModule } from '@angular/common';
import { NgModule } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterModule } from '@angular/router';

import { AnswerModule } from '../shared/answer/answer.module';
import { ReportComponent } from './report.component';

/** The screen module of this folder, loaded by the route table. Session S8 builds it. */
@NgModule({
  declarations: [ReportComponent],
  imports: [
    CommonModule, FormsModule, AnswerModule,
    RouterModule.forChild([{ path: '', component: ReportComponent }]),
  ],
})
export class ReportModule {}
