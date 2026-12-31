import { Component, ElementRef, inject } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { NavigationEnd, Router } from '@angular/router';
import { distinctUntilChanged, filter, map, skip } from 'rxjs';

/** The root component: the shell of `CoreModule`, which holds the outlet of the screens. */
@Component({
  selector: 'aia-root',
  standalone: false,
  template: '<aia-shell></aia-shell>',
})
export class AppComponent {
  constructor() {
    const host: ElementRef<HTMLElement> = inject(ElementRef);
    // The element that had the focus goes with the old screen. The first screen, and a change of
    // the query only, leave the focus where it is.
    inject(Router)
      .events.pipe(
        filter((event) => event instanceof NavigationEnd),
        map((event) => event.urlAfterRedirects.split('?')[0]),
        distinctUntilChanged(),
        skip(1),
        takeUntilDestroyed(),
      )
      .subscribe(() => {
        // A screen under the header scrolls with the window: a new one starts at its top.
        window.scrollTo(0, 0);
        host.nativeElement.querySelector('main')?.focus({ preventScroll: true });
      });
  }
}
