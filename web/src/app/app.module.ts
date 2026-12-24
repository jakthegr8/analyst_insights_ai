import {
  provideHttpClient,
  withInterceptorsFromDi,
  withXsrfConfiguration,
} from '@angular/common/http';
import { NgModule } from '@angular/core';
import { BrowserModule } from '@angular/platform-browser';
import { provideAnimationsAsync } from '@angular/platform-browser/animations/async';

import { AppRoutingModule } from './app-routing.module';
import { AppComponent } from './app.component';
import { CoreModule } from './core/core.module';

/**
 * The root module. Session S0 owns this file, the route table and the root component.
 *
 * A screen is a feature module of its own folder, loaded by the route table. What every
 * screen shares comes from `CoreModule` (session S7), which this module imports once: an
 * interceptor or a library set-up that S7 adds there needs no change here.
 */
@NgModule({
  declarations: [AppComponent],
  imports: [BrowserModule, CoreModule, AppRoutingModule],
  providers: [
    // The animation engine is 61 kB, and no component of the application has an Angular
    // animation: Material moves with CSS. The engine comes only when a component needs it.
    provideAnimationsAsync(),
    provideHttpClient(
      withXsrfConfiguration({ cookieName: 'XSRF-TOKEN', headerName: 'X-XSRF-TOKEN' }),
      withInterceptorsFromDi(),
    ),
  ],
  bootstrap: [AppComponent],
})
export class AppModule {}
