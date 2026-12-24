import { HttpErrorResponse } from '@angular/common/http';
import { Component, inject, OnInit } from '@angular/core';
import { ActivatedRoute, Router } from '@angular/router';

import { SessionService } from '../core/session.service';
import { waitText } from '../core/wait-text';

/** The sign-in screen: the sign-in form, or the change form of a temporary password. */
@Component({
  selector: 'aia-sign-in',
  standalone: false,
  templateUrl: './sign-in.component.html',
  styleUrl: './sign-in.component.css',
})
export class SignInComponent implements OnInit {
  readonly session = inject(SessionService);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);

  readonly cards = [
    {
      title: 'Ask across reports',
      text: 'The number comes first, with its currency, unit and date. Every fact has a citation.',
    },
    {
      title: 'Summarise a report',
      text: 'A short or a longer summary of one report, then questions on that report alone.',
    },
    {
      title: 'Coverage and ratings',
      text: 'Look up ratings and targets by company, sector or analyst.',
    },
    {
      title: 'Find reports',
      text: 'Search by company, date and type, or by the topic a report discusses.',
    },
    {
      title: 'Suggested follow-ups',
      text: 'After each answer, the next questions an analyst is likely to ask.',
    },
    {
      title: 'No answer without evidence',
      text: 'When the research does not hold the answer, the assistant says so.',
    },
  ];

  name = '';
  password = '';
  newPassword = '';
  repeated = '';
  busy = false;
  message = '';

  get canChange(): boolean {
    return (
      !this.busy &&
      !!this.password &&
      !this.tooShort &&
      !this.differs
    );
  }

  get tooShort(): boolean {
    return this.newPassword.length < 12;
  }

  get differs(): boolean {
    return this.newPassword !== this.repeated;
  }

  ngOnInit(): void {
    if (this.session.state) {
      void this.goOn();
    } else {
      // This call also sets the cookie that the sign-in needs. The shell shows its failure.
      this.session.load().subscribe({ next: () => void this.goOn(), error: () => undefined });
    }
  }

  signIn(): void {
    if (this.busy || !this.name.trim() || !this.password) return;
    this.busy = true;
    this.message = '';
    this.session.signIn(this.name.trim(), this.password).subscribe({
      next: () => this.done(),
      error: (error: HttpErrorResponse) => {
        this.busy = false;
        this.password = '';
        this.message =
          error.status === 401
            ? 'The user name or the password is not correct.'
            : error.status === 429
              ? `Too many tries. Try again ${waitText(error)}.`
              : 'You cannot sign in at the moment. Try again in a few minutes.';
      },
    });
  }

  change(): void {
    if (!this.canChange) return;
    this.busy = true;
    this.message = '';
    this.session.changePassword(this.password, this.newPassword).subscribe({
      next: () => this.done(),
      error: () => {
        this.busy = false;
        this.message =
          'The password was not changed. Check the current password, and choose a new one that differs from it.';
      },
    });
  }

  private done(): void {
    this.password = this.newPassword = this.repeated = '';
    // The button stays busy until the next screen is open: its code may still load.
    void this.goOn().finally(() => (this.busy = false));
  }

  /** Opens the wanted screen when the user is signed in and has a password of their own. */
  private goOn(): Promise<unknown> {
    if (this.session.state && !this.session.state.must_change_password) {
      return this.router.navigateByUrl(this.route.snapshot.queryParamMap.get('next') ?? '/');
    }
    return Promise.resolve();
  }
}
