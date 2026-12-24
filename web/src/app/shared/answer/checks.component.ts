import { Component, Input } from '@angular/core';

import { Checks } from '../../core/api.types';

/** One line of "Checks on this turn". */
interface CheckLine {
  name: string;
  /** What the check does. */
  about: string;
  result: string;
  good: boolean;
  /** The check stopped something. */
  bad: boolean;
  /** The check did not run. */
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
          @for (line of lines(checks); track line.name) {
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

  readonly lines = checkLines;
}

export function checkLines(checks: Checks): CheckLine[] {
  const gate = checks.evidence_gate;
  const { released, removed } = checks.sentences;
  const total = released + removed;
  return [
    {
      name: 'Prompt attack check',
      about: 'Looks for text that tries to change the rules of the assistant.',
      result: RESULTS[checks.prompt_attack],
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
      name: 'Evidence gate',
      about: 'Asks whether the passages that were found are enough for an answer.',
      result: gate ? (gate.passed ? 'Passed' : 'Not passed') : 'Not run',
      good: !!gate?.passed,
      bad: !!gate && !gate.passed,
      idle: !gate,
    },
    {
      name: 'Sentence and support checks',
      about: 'Checks each sentence against its source. The result: sentences shown, of sentences written.',
      result: total ? `${released} of ${total}` : 'Not run',
      good: total > 0 && removed === 0,
      bad: removed > 0,
      idle: !total,
    },
  ];
}

/** The checks in one line, for the head of a panel: the first check that stopped something. */
export function checkSummary(checks: Checks): string {
  const lines = checkLines(checks);
  const { released, removed } = checks.sentences;
  const stopped = lines.find((line) => line.bad && line.name !== 'Sentence and support checks');
  if (stopped) return `Checks: ${stopped.name.toLowerCase()}, ${stopped.result.toLowerCase()}.`;
  if (released + removed) {
    return `Checks: ${released} of ${released + removed} sentences passed and are shown.`;
  }
  return 'Checks: nothing was stopped.';
}
