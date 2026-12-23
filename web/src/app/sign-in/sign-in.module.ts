import { CommonModule } from '@angular/common';
import { NgModule } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterModule } from '@angular/router';

import { SignInComponent } from './sign-in.component';

/** The screen module of this folder, loaded by the route table. Session S7 builds it. */
@NgModule({
  declarations: [SignInComponent],
  imports: [
    CommonModule, FormsModule,
    RouterModule.forChild([{ path: '', component: SignInComponent }]),
  ],
})
export class SignInModule {}
