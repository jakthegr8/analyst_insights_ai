import { CommonModule } from '@angular/common';
import { NgModule } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatAutocompleteModule } from '@angular/material/autocomplete';
import { RouterModule } from '@angular/router';

import { PagerModule } from '../core/pager.component';
import { AnswerModule } from '../shared/answer/answer.module';
import { ReportViewerModule } from '../shared/report-viewer/report-viewer.module';
import { AskDeleteComponent } from './ask-delete.component';
import { CompanyFieldComponent } from './company-field.component';
import { DraftComponent } from './draft.component';
import { ModelNewComponent } from './model-new.component';
import { ModelComponent } from './model.component';
import {
  NavSensitivityComponent,
  NavValueComponent,
  NavYearsComponent,
} from './nav-tables.component';
import { NoteFieldsComponent } from './note-fields.component';
import { NoteNewComponent } from './note-new.component';
import { NoteComponent } from './note.component';
import { NotesListComponent } from './notes-list.component';
import { SoundComponent } from './sound.component';

/** The screen module of this folder, loaded by the route table. */
@NgModule({
  declarations: [
    AskDeleteComponent,
    CompanyFieldComponent,
    DraftComponent,
    ModelComponent,
    ModelNewComponent,
    NavSensitivityComponent,
    NavValueComponent,
    NavYearsComponent,
    NoteComponent,
    NoteFieldsComponent,
    NoteNewComponent,
    NotesListComponent,
    SoundComponent,
  ],
  imports: [
    CommonModule,
    FormsModule,
    MatAutocompleteModule,
    PagerModule,
    AnswerModule,
    ReportViewerModule,
    RouterModule.forChild([
      { path: '', component: NotesListComponent },
      {
        path: 'new',
        component: NoteNewComponent,
        canDeactivate: [(page: NoteNewComponent) => page.mayLeave()],
      },
      { path: 'models/new', component: ModelNewComponent },
      { path: 'models/:model_id', component: ModelComponent },
      { path: 'drafts/:draft_id', component: DraftComponent },
      { path: ':note_id', component: NoteComponent },
    ]),
  ],
})
export class NotesModule {}
