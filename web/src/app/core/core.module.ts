import { CommonModule } from '@angular/common';
import { HTTP_INTERCEPTORS } from '@angular/common/http';
import { NgModule } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatMenuModule } from '@angular/material/menu';
import { MatSidenavModule } from '@angular/material/sidenav';
import { RouterModule } from '@angular/router';
import { NgxUiLoaderModule } from 'ngx-ui-loader';

import { AheadInterceptor } from './ahead';
import { ChatFrameComponent } from './chat-frame/chat-frame.component';
import { CreditComponent } from './credit.component';
import { DeleteConversationModule } from './delete-conversation.component';
import { PagerModule } from './pager.component';
import { ReadKeysComponent } from './read-keys.component';
import { SessionInterceptor } from './session.interceptor';
import { ShellComponent } from './shell/shell.component';
import { ViewSwitchComponent } from './view-switch.component';

/**
 * What every screen shares: the shell with the frame of each view, and the set-up that is done
 * once (interceptors, loader). The root module imports it; no feature module does.
 */
@NgModule({
  declarations: [
    ShellComponent,
    ChatFrameComponent,
    ViewSwitchComponent,
    CreditComponent,
    ReadKeysComponent,
  ],
  imports: [
    CommonModule,
    FormsModule,
    RouterModule,
    PagerModule,
    DeleteConversationModule,
    // The side bar of the chat view, and the account menu of its rail.
    MatSidenavModule,
    MatMenuModule,
    // A screen starts it with `NgxUiLoaderService.start('<screen>')` for its first data.
    NgxUiLoaderModule.forRoot({
      fgsColor: 'var(--aia-brand)',
      fgsSize: 48,
      overlayColor: 'color-mix(in srgb, var(--aia-paper) 70%, transparent)',
      hasProgressBar: false,
    }),
  ],
  providers: [
    { provide: HTTP_INTERCEPTORS, useClass: SessionInterceptor, multi: true },
    // After the session: a 401 that came early ends the session too.
    { provide: HTTP_INTERCEPTORS, useClass: AheadInterceptor, multi: true },
  ],
  exports: [ShellComponent],
})
export class CoreModule {}
