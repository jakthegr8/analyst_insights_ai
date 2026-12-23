import { Component, Input } from '@angular/core';

import { Checks } from '../../core/api.types';

/** The five lines of "Checks on this turn". */
@Component({
  selector: 'aia-checks',
  standalone: false,
  template: `
    @if (checks) {
      <section data-testid="checks">
        <h3>Checks on this turn</h3>
        <dl>
          @for (line of lines(checks); track line.name) {
            <div>
              <dt>{{ line.name }}</dt>
              <dd [class.good]="line.good">{{ line.result }}</dd>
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

  private readonly results = {
    passed: 'Passed',
    blocked: 'Stopped',
    unavailable: 'Not available',
    clear: 'Clear',
  };

  lines(checks: Checks): { name: string; result: string; good: boolean }[] {
    const gate = checks.evidence_gate;
    const { released, removed } = checks.sentences;
    const total = released + removed;
    return [
      {
        name: 'Prompt attack check',
        result: this.results[checks.prompt_attack],
        good: checks.prompt_attack === 'passed',
      },
      {
        name: 'Personal-data check',
        result: this.results[checks.personal_data],
        good: checks.personal_data === 'passed',
      },
      {
        name: 'Restricted list',
        result: this.results[checks.restricted_list],
        good: checks.restricted_list === 'clear',
      },
      {
        name: 'Evidence gate',
        result: gate ? (gate.passed ? 'Passed' : 'Not passed') : 'Not run',
        good: !!gate?.passed,
      },
      {
        name: 'Sentence and support checks',
        result: total ? `${released} of ${total}` : 'Not run',
        good: total > 0 && removed === 0,
      },
    ];
  }
}
