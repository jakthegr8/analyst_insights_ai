import { Component } from '@angular/core';

/** The root component: the shell of `CoreModule`, which holds the outlet of the screens. */
@Component({
  selector: 'aia-root',
  standalone: false,
  template: '<aia-shell></aia-shell>',
})
export class AppComponent {}
