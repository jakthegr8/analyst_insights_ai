import { CommonModule } from '@angular/common';
import { NgModule } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatAutocompleteModule } from '@angular/material/autocomplete';
import { RouterModule } from '@angular/router';

import { AnswerModule } from '../shared/answer/answer.module';
import { AskedPanelModule } from '../shared/report-viewer/asked-panel.component';
import { CoverageComponent } from './coverage.component';

/** The screen module of this folder, loaded by the route table. */
@NgModule({
  declarations: [CoverageComponent],
  imports: [
    CommonModule,
    FormsModule,
    MatAutocompleteModule,
    AnswerModule,
    AskedPanelModule,
    RouterModule.forChild([{ path: '', component: CoverageComponent }]),
  ],
})
export class CoverageModule {}
