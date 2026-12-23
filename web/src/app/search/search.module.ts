import { CommonModule } from '@angular/common';
import { NgModule } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatAutocompleteModule } from '@angular/material/autocomplete';
import { RouterModule } from '@angular/router';

import { AnswerModule } from '../shared/answer/answer.module';
import { SearchComponent } from './search.component';

/** The screen module of this folder, loaded by the route table. */
@NgModule({
  declarations: [SearchComponent],
  imports: [
    CommonModule,
    FormsModule,
    MatAutocompleteModule,
    AnswerModule,
    RouterModule.forChild([{ path: '', component: SearchComponent }]),
  ],
})
export class SearchModule {}
