import { CommonModule } from '@angular/common';
import { HTTP_INTERCEPTORS } from '@angular/common/http';
import { NgModule } from '@angular/core';
import { RouterModule } from '@angular/router';
import { NgxUiLoaderModule } from 'ngx-ui-loader';

import { SessionInterceptor } from './session.interceptor';
import { ShellComponent } from './shell/shell.component';

/**
 * What every screen shares: the shell, and the set-up that is done once (interceptors,
 * loader). The root module imports it; no feature module does.
 */
@NgModule({
  declarations: [ShellComponent],
  imports: [
    CommonModule,
    RouterModule,
    // A screen starts it with `NgxUiLoaderService.start('<screen>')` for its first data.
    NgxUiLoaderModule.forRoot({
      fgsColor: '#8b1d41',
      fgsSize: 48,
      overlayColor: 'rgba(255, 255, 255, 0.7)',
      hasProgressBar: false,
    }),
  ],
  providers: [{ provide: HTTP_INTERCEPTORS, useClass: SessionInterceptor, multi: true }],
  exports: [ShellComponent],
})
export class CoreModule {}
