import { inject, NgModule } from '@angular/core';
import { RouterModule, Routes } from '@angular/router';

import { sessionGuard } from './core/session.guard';
import { ViewService } from './core/view.service';

/** The start route opens the ask screen of the view that the browser keeps. */
const start = () => inject(ViewService).askRoute;

/** The routes of docs/contracts.md, section 8. Each screen is loaded when it is first opened. */
export const routes: Routes = [
  {
    path: 'sign-in',
    loadChildren: () => import('./sign-in/sign-in.module').then((m) => m.SignInModule),
  },
  {
    path: 'ask',
    canActivate: [sessionGuard],
    loadChildren: () => import('./ask/ask.module').then((m) => m.AskModule),
  },
  {
    path: 'reports/:document_id',
    canActivate: [sessionGuard],
    loadChildren: () => import('./report/report.module').then((m) => m.ReportModule),
  },
  {
    path: 'reports',
    canActivate: [sessionGuard],
    loadChildren: () => import('./search/search.module').then((m) => m.SearchModule),
  },
  {
    path: 'coverage',
    canActivate: [sessionGuard],
    loadChildren: () => import('./coverage/coverage.module').then((m) => m.CoverageModule),
  },
  {
    path: 'chat',
    canActivate: [sessionGuard],
    loadChildren: () => import('./chat/chat.module').then((m) => m.ChatModule),
  },
  { path: '', pathMatch: 'full', redirectTo: start },
  { path: '**', redirectTo: start },
];

@NgModule({
  imports: [RouterModule.forRoot(routes, { useHash: true })],
  exports: [RouterModule],
})
export class AppRoutingModule {}
