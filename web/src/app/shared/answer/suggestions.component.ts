import { Component, EventEmitter, inject, Input, OnChanges, OnDestroy, Output } from '@angular/core';
import { finalize, Subscription } from 'rxjs';

import { Suggestion } from '../../core/api.types';
import { SuggestionsService } from '../../core/suggestions.service';

/** Up to 3 follow-up chips, and the switch that turns the suggestions off and on. */
@Component({
  selector: 'aia-suggestions',
  standalone: false,
  templateUrl: './suggestions.component.html',
  styleUrls: ['./panel.css', './suggestions.component.css'],
})
export class SuggestionsComponent implements OnChanges, OnDestroy {
  @Input() items: Suggestion[] = [];
  /** False while the turn runs. The row of the switch shows under a turn that has ended. */
  @Input() ended = true;
  /** The answered turn. With the switch on and no item, the part asks the server for some. */
  @Input() turn_id: string | null = null;
  /** The turn is a reply to small talk: its questions show also with the switch off. */
  @Input() small_talk = false;
  @Output() readonly pick = new EventEmitter<Suggestion>();

  readonly choice = inject(SuggestionsService);
  /** The user turned the suggestions on here: the row stays, and the focus with it. */
  turnedOn = false;
  /** The note on speed shows: from the moment the user turns the suggestions on to its fade. */
  note = false;
  /** The server looks for suggestions now. */
  finding = false;

  private later: Suggestion[] = [];
  /** The turn that `later` is for, or that the running call is for. */
  private askedFor: string | null = null;
  private call = Subscription.EMPTY;

  get shown(): Suggestion[] {
    return this.items.length ? this.items : this.later;
  }

  /** The questions to start with, under small talk. They took no wait, so no switch is there. */
  get starters(): boolean {
    return this.small_talk && this.items.length > 0;
  }

  ngOnChanges(): void {
    this.find();
  }

  ngOnDestroy(): void {
    this.call.unsubscribe();
  }

  set(on: boolean): void {
    this.choice.set(on);
    this.turnedOn = on;
    this.note = on;
    this.find();
  }

  /** Suggestions for an answer that was asked without them. */
  private find(): void {
    const wanted =
      this.choice.on && this.ended && !this.items.length ? this.turn_id : null;
    if (wanted === this.askedFor) return;
    this.call.unsubscribe();
    this.askedFor = wanted;
    this.later = [];
    if (!wanted) return;
    this.finding = true;
    this.call = this.choice
      .find(wanted)
      .pipe(finalize(() => (this.finding = false)))
      .subscribe({
        next: (items) => (this.later = items),
        error: () => undefined, // as with a turn that has none: a suggestion is a convenience
      });
  }
}
