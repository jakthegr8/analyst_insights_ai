import { CommonModule } from '@angular/common';
import { NgModule } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterModule } from '@angular/router';

import { DeleteConversationModule } from '../core/delete-conversation.component';
import { AnswerModule } from '../shared/answer/answer.module';
import { AskComponent } from './ask.component';

/** The screen module of this folder, loaded by the route table. Session S7 builds it. */
@NgModule({
  declarations: [AskComponent],
  imports: [
    CommonModule, FormsModule, AnswerModule, DeleteConversationModule,
    RouterModule.forChild([{ path: '', component: AskComponent }]),
  ],
})
export class AskModule {}
