import { CommonModule } from '@angular/common';
import { NgModule } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatSidenavModule } from '@angular/material/sidenav';
import { MatSlideToggleModule } from '@angular/material/slide-toggle';
import { RouterModule } from '@angular/router';

import { AnswerModule } from '../shared/answer/answer.module';
import { ChatComponent } from './chat.component';

/** The ask screen of the chat view, loaded by the route table at `#/chat`. */
@NgModule({
  declarations: [ChatComponent],
  imports: [
    CommonModule,
    FormsModule,
    MatSidenavModule,
    MatSlideToggleModule,
    AnswerModule,
    RouterModule.forChild([{ path: '', component: ChatComponent }]),
  ],
})
export class ChatModule {}
