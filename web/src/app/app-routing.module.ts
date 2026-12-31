import { inject, NgModule } from '@angular/core';
import { PreloadAllModules, RouterModule, Routes } from '@angular/router';

import { CLASSIC_VIEW } from './core/classic-view';
import { sessionGuard } from './core/session.guard';
import { ViewService } from './core/view.service';

/** The start route opens the ask screen of the view that the browser keeps. */
const start = () => inject(ViewService).askRoute;

/** The title of the browser tab: the screen first, so that tabs and the history tell them apart. */
const titled = (screen: string) => `${screen} · Analyst Insights AI`;

/**
 * The routes of docs/contracts.md, section 8. The code of a screen is a file of its own: the first
 * screen asks for its own, and the code of the others is fetched ahead when it has opened.
 * The chat screen and the report screen have no title here: each names the tab itself, after
 * its conversation or its report. A title of the route would come back at every change of the
 * address, as when the user turns a page of the report.
 */
export const routes: Routes = [
  {
    path: 'sign-in',
    title: titled('Sign in'),
    loadChildren: () => import('./sign-in/sign-in.module').then((m) => m.SignInModule),
  },
  CLASSIC_VIEW
    ? {
        path: 'ask',
        title: titled('Ask'),
        canActivate: [sessionGuard],
        loadChildren: () => import('./ask/ask.module').then((m) => m.AskModule),
      }
    : // An address that somebody kept still works. The redirect is relative: the conversation of
      // the address stays.
      { path: 'ask', redirectTo: 'chat' },
  {
    path: 'reports/:document_id',
    canActivate: [sessionGuard],
    loadChildren: () => import('./report/report.module').then((m) => m.ReportModule),
  },
  {
    path: 'reports',
    title: titled('Find reports'),
    canActivate: [sessionGuard],
    loadChildren: () => import('./search/search.module').then((m) => m.SearchModule),
  },
  {
    path: 'coverage',
    title: titled('Coverage and ratings'),
    canActivate: [sessionGuard],
    loadChildren: () => import('./coverage/coverage.module').then((m) => m.CoverageModule),
  },
  {
    path: 'results',
    title: titled('Results'),
    canActivate: [sessionGuard],
    loadChildren: () => import('./results/results.module').then((m) => m.ResultsModule),
  },
  {
    path: 'notes',
    title: titled('My notes'),
    canActivate: [sessionGuard],
    loadChildren: () => import('./notes/notes.module').then((m) => m.NotesModule),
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
  imports: [
    RouterModule.forRoot(routes, { useHash: true, preloadingStrategy: PreloadAllModules }),
  ],
  exports: [RouterModule],
})
export class AppRoutingModule {}
