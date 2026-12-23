import { spawnSync } from 'node:child_process';

import { expect, test } from '@playwright/test';

// The lint configuration is part of the workspace, so its rule is tested here, without a
// browser. Scenario: The lint rule (docs/specs/09-web-ui.md).

const component = (template: string, body = "text = '';") => `
import { Component } from '@angular/core';

@Component({ selector: 'aia-sample', standalone: false, template: \`${template}\` })
export class SampleComponent {
  ${body}
}
`;

/** The messages of the rule for a file with this content, from the lint step itself. */
function refused(code: string, file = 'src/app/sample.component.ts'): string[] {
  const run = spawnSync(
    'node_modules/.bin/eslint',
    ['--stdin', '--stdin-filename', file, '--format', 'json'],
    { input: code, encoding: 'utf8' },
  );
  const results: { messages: { ruleId: string; severity: number; message: string }[] }[] =
    JSON.parse(run.stdout);
  const found = results
    .flatMap((result) => result.messages)
    .filter((message) => message.ruleId === 'no-restricted-syntax' && message.severity === 2);
  expect(run.status, 'the lint step fails when the rule finds something').toBe(found.length ? 1 : 0);
  return found.map((message) => message.message);
}

test('The lint rule: innerHTML in a template fails the lint step', () => {
  expect(refused(component('<p>{{ text }}</p>'))).toEqual([]);
  expect(refused(component('<p [innerHTML]="text"></p>'))).toHaveLength(1);
  expect(refused(component('<p innerHTML="{{ text }}"></p>'))).toHaveLength(1);
  expect(refused('<p [innerHTML]="text"></p>\n', 'src/app/sample.component.html')).toHaveLength(1);
});

test('The lint rule: bypassSecurityTrust in code fails the lint step', () => {
  const body = `
  constructor(private readonly sanitizer: DomSanitizer) {}
  html() { return this.sanitizer.bypassSecurityTrustHtml('<b>x</b>'); }`;
  const code = "import { DomSanitizer } from '@angular/platform-browser';" + component('', body);
  expect(refused(code)).toHaveLength(1);
});
