import { CommonModule } from '@angular/common';
import { NgModule } from '@angular/core';
import { RouterModule } from '@angular/router';

import { ShellComponent } from './shell/shell.component';

/**
 * What every screen shares: the shell, and the set-up that is done once (interceptors,
 * loader). The root module imports it; no feature module does. Session S7 builds it.
 */
@NgModule({
  declarations: [ShellComponent],
  imports: [CommonModule, RouterModule],
  exports: [ShellComponent],
})
export class CoreModule {}
