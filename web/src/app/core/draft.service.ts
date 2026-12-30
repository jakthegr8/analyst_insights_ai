import { inject, Injectable } from '@angular/core';

import { SessionService } from './session.service';

/**
 * The question that the user did not send yet. It is held in memory only. It stays when the user
 * opens another screen, and when the session ends by itself and the same user signs in again.
 */
@Injectable({ providedIn: 'root' })
export class DraftService {
  private readonly session = inject(SessionService);
  private text = '';
  private owner?: string;

  constructor() {
    this.session.state$.subscribe((state) => {
      const user = state?.user.user_key;
      // No user: a session that ended by itself keeps the text for its user. A sign-out does not.
      if (user ? user !== this.owner : !this.session.ended) this.text = '';
      this.owner = user ?? this.owner;
    });
  }

  read(): string {
    return this.text;
  }

  keep(text: string): void {
    // After a sign-out the screen closes and hands over its text: nobody owns it then.
    if (this.session.state || this.session.ended) this.text = text;
  }
}
