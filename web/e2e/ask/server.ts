import { execFileSync } from 'node:child_process';
import { randomUUID } from 'node:crypto';

import type { Page } from '@playwright/test';

import { expect } from '../support/app';

/** Signs in through the development sign-in route and opens a screen. */
export async function openAs(page: Page, name: string, route = '/ask'): Promise<void> {
  await page.goto(`/dev/login?as=${name}&next=${encodeURIComponent(`/#${route}`)}`);
  await expect(page.getByTestId('user')).not.toBeEmpty();
}

/** Asks on the ask screen and waits for the end of the turn. */
export async function ask(page: Page, question: string): Promise<void> {
  await page.getByTestId('question').fill(question);
  await page.getByTestId('question').press('Enter');
  const turn = page.locator('.turn').first();
  await expect(turn.getByTestId('asked')).toHaveText(question);
  await expect(turn.getByTestId('saved')).toBeVisible();
}

/** Creates an account with the account tool. Nobody knows a password of the sample accounts. */
export function newAccount(): { name: string; password: string } {
  const name = `e2e-${randomUUID().slice(0, 8)}`;
  const output = execFileSync(
    'uv',
    `run python -m app.cli.accounts create --by e2e ${name} --role analyst --side sell`.split(' '),
    // The store of playwright.config.ts.
    { cwd: '..', env: { ...process.env, AIA_STORE_ROOT: 'data/e2e-store' }, encoding: 'utf8' },
  );
  const password = /shown once: (\S+)/.exec(output)?.[1];
  if (!password) throw new Error('The account tool gave no password.');
  return { name, password };
}
