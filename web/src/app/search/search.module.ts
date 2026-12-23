import { CommonModule } from '@angular/common';
import { NgModule } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterModule } from '@angular/router';

import { AnswerModule } from '../shared/answer/answer.module';
import { SearchComponent } from './search.component';

/** The screen module of this folder, loaded by the route table. Session S8 builds it. */
@NgModule({
  declarations: [SearchComponent],
  imports: [
    CommonModule, FormsModule, AnswerModule,
    RouterModule.forChild([{ path: '', component: SearchComponent }]),
  ],
})
export class SearchModule {}
