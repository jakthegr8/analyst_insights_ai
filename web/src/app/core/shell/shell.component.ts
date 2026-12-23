import { Component, inject } from '@angular/core';
import { Router } from '@angular/router';

import { SessionService } from '../session.service';

/** The shell: the header, who is signed in, the navigation and the outlet of the screens. */
@Component({
  selector: 'aia-shell',
  standalone: false,
  templateUrl: './shell.component.html',
  styleUrl: './shell.component.css',
})
export class ShellComponent {
  readonly session = inject(SessionService);
  private readonly router = inject(Router);

  readonly links = [
    { route: '/ask', text: 'Ask' },
    { route: '/reports', text: 'Reports' },
    { route: '/coverage', text: 'Coverage and ratings' },
  ];
  readonly sides = { buy: 'Buy side', sell: 'Sell side', none: '' };
  signOutFailed = false;

  signOut(): void {
    this.signOutFailed = false;
    this.session.signOut().subscribe({
      next: () => void this.router.navigateByUrl('/sign-in'),
      error: () => (this.signOutFailed = true),
    });
  }

  reload(): void {
    location.reload();
  }
}
