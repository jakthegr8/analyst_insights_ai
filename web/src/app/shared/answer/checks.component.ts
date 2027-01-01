import { Component, Input } from '@angular/core';

import { Checks, Decline } from '../../core/api.types';

/** One line of "Checks on this turn". */
interface CheckLine {
  name: string;
  /** What the check does. */
  about: string;
  result: string;
  good: boolean;
  /** The check stopped something. */
  bad: boolean;
  /** The check was not needed, or it was not available. */
  idle: boolean;
}

const RESULTS = {
  passed: 'Passed',
  blocked: 'Stopped',
  unavailable: 'Not available',
  clear: 'Clear',
};

/** The five lines of "Checks on this turn". Each has one line that says what the check does. */
@Component({
  selector: 'aia-checks',
  standalone: false,
  template: `
    @if (checks) {
      <section data-testid="checks">
        <h3>Checks on this turn</h3>
        <dl>
          @for (line of lines(checks, decline); track line.name) {
            <div [class.bad]="line.bad" [class.idle]="line.idle">
              <dt>{{ line.name }}</dt>
              <dd [class.good]="line.good">{{ line.result }}</dd>
              <dd class="about">{{ line.about }}</dd>
            </div>
          }
        </dl>
      </section>
    }
  `,
  styleUrl: './panel.css',
})
export class ChecksComponent {
  @Input() checks: Checks | null = null;
  /** The decline of the turn: the passages can pass the check and still hold no answer. */
  @Input() decline: Decline | null = null;

  readonly lines = checkLines;
}

export function checkLines(checks: Checks, decline: Decline | null = null): CheckLine[] {
  const gate = checks.evidence_gate;
  const { released, removed } = checks.sentences;
  const total = released + removed;
  // The gate looks at the scores of the passages. The writer reads them, and can find no answer.
  const unanswered = !!gate?.passed && !total && decline?.reason === 'no_evidence';
  const enough = !!gate?.passed && !unanswered;
  return [
    {
      name: 'Attempt to change the rules',
      about: 'Looks for text that tries to change the rules of the assistant.',
      result: checks.prompt_attack === 'passed' ? 'None found' : RESULTS[checks.prompt_attack],
      good: checks.prompt_attack === 'passed',
      bad: checks.prompt_attack === 'blocked',
      idle: checks.prompt_attack === 'unavailable',
    },
    {
      name: 'Personal-data check',
      about: 'Looks for personal data in the question.',
      result: RESULTS[checks.personal_data],
      good: checks.personal_data === 'passed',
      bad: checks.personal_data === 'blocked',
      idle: checks.personal_data === 'unavailable',
    },
    {
      name: 'Restricted list',
      about: 'Looks for a company whose content must not be shown.',
      result: RESULTS[checks.restricted_list],
      good: checks.restricted_list === 'clear',
      bad: checks.restricted_list === 'blocked',
      idle: false,
    },
    {
      name: 'Enough evidence',
      about: unanswered
        ? 'Passages on the subject were found, but they do not hold an answer.'
        : gate
          ? 'Asks whether the passages that were found are enough for an answer.'
          : 'No passage was looked for, so there was nothing to check.',
      result: gate ? (enough ? 'Passed' : 'Not passed') : 'Not needed',
      good: enough,
      bad: !!gate && !enough,
      idle: !gate,
    },
    {
      name: 'Sentence and support checks',
      about: total
        ? 'Checks each sentence against its source. The result: sentences shown, of sentences written.'
        : 'The assistant wrote no sentence, so there was nothing to check.',
      result: total ? `${released} of ${total}` : 'Not needed',
      good: total > 0 && removed === 0,
      bad: removed > 0,
      idle: !total,
    },
  ];
}

/** The checks in one line, for the head of a panel: the first check that stopped something. */
export function checkSummary(checks: Checks, decline: Decline | null = null): string {
  const lines = checkLines(checks, decline);
  const { released, removed } = checks.sentences;
  const stopped = lines.find((line) => line.bad && line.name !== 'Sentence and support checks');
  if (stopped) return `Checks: ${stopped.name.toLowerCase()}, ${stopped.result.toLowerCase()}.`;
  if (released + removed) {
    return `Checks: ${released} of ${released + removed} sentences passed and are shown.`;
  }
  return 'Checks: nothing was stopped.';
}
