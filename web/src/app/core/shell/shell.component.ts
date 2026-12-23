import { Component } from '@angular/core';

/**
 * The shell: the header, the navigation and the outlet of the screens.
 *
 * Stub: the product name and a link to each screen. Session S7 builds the shell of
 * docs/specs/09-web-ui.md ("The shell shows who is signed in").
 */
@Component({
  selector: 'aia-shell',
  standalone: false,
  templateUrl: './shell.component.html',
  styleUrl: './shell.component.css',
})
export class ShellComponent {
  readonly links = [
    { route: '/ask', text: 'Ask' },
    { route: '/reports', text: 'Reports' },
    { route: '/coverage', text: 'Coverage and ratings' },
  ];
}
