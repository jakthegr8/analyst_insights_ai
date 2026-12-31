import type { Page } from '@playwright/test';

import { accessibilityFindings } from '../ask/accessibility';
import { newAccount } from '../ask/server';
import { expect, test } from '../support/app';
import { sentTurns } from './open';

// "The report screen keeps the questions of the user" (docs/specs/09-web-ui.md). The window is
// that of a laptop.

test.use({ viewport: { width: 1440, height: 780 } });

const FIRST = 'What does the higher multiple reflect?';
const SECOND = 'What are the risks?';

/** Opens a report as a user who has asked nothing yet. */
async function openAsNewUser(page: Page, route: string): Promise<void> {
  const { name, password } = newAccount();
  await page.goto(`/#${route}`);
  await page.getByTestId('user-name').fill(name);
  await page.getByTestId('password').fill(password);
  await page.getByTestId('sign-in').click();
  await page.getByTestId('current-password').fill(password);
  await page.getByTestId('new-password').fill('a sample text');
  await page.getByTestId('repeated-password').fill('a sample text');
  await page.getByTestId('change-password').click();
  await expect(page.getByTestId('report-title')).toBeVisible();
}

const questions = (page: Page) => page.getByTestId('asked-question');

/** Asks on the report and waits for the end of the turn, which is the first of the panel. */
async function ask(page: Page, question: string): Promise<void> {
  const place = page.getByTestId('report-ask');
  await place.getByRole('textbox').fill(question);
  await place.getByRole('textbox').press('Enter');
  await expect(questions(page).first()).toHaveText(question);
  await expect(page.getByTestId('asked-answer').first().getByTestId('saved')).toBeVisible();
}

test('Two questions on one report, and the questions of a report that is opened again', async ({
  page,
}) => {
  const sent = sentTurns(page);
  await openAsNewUser(page, '/reports/RPT000124');
  // A summary of the report is no question.
  await page.getByTestId('summary-long').click();
  await expect(page.getByTestId('summary').getByTestId('saved')).toBeVisible();
  await ask(page, FIRST);
  await ask(page, SECOND);
  await expect(questions(page)).toHaveText([SECOND, FIRST]);

  for (const again of [
    async () => {
      await page.getByRole('link', { name: 'Back to reports' }).click();
      await expect(page.getByTestId('report-row').first()).toBeVisible();
      await page.goBack();
    },
    () => page.reload(),
  ]) {
    await again();
    await expect(questions(page)).toHaveText([SECOND, FIRST]);
    // The newest answer shows. The older one shows its question, until the user opens it.
    await expect(page.getByTestId('asked-answer').getByTestId('saved')).toHaveCount(1);
    await expect(page.getByTestId('report-title')).toBeInViewport(); // the view stays
  }

  // A citation of the older answer marks the source under that answer, and opens its page.
  const older = page.getByTestId('asked-answer').last();
  await older.getByTestId('asked-toggle').click();
  await older.getByTestId('citation').last().click();
  await expect(older.locator('[data-testid="source"].active')).toHaveCount(1);
  await expect(page.locator('[data-testid="source"].active')).toHaveCount(1);
  await expect(page.getByTestId('viewer-marked')).toBeVisible();
  expect(await accessibilityFindings(page)).toEqual([]);

  await ask(page, 'What is the price target?');
  await expect(questions(page)).toHaveText(['What is the price target?', SECOND, FIRST]);
  // One conversation holds the three questions. The browser keeps no answer.
  const asked = sent.filter((turn) => turn['question']);
  const [first, ...later] = asked.map((turn) => turn['conversation_id']);
  expect(first).toBeNull();
  expect(new Set(later).size).toBe(1);
  expect(later[0]).toBeTruthy();
  const kept = await page.evaluate(() => JSON.stringify([{ ...localStorage }, { ...sessionStorage }]));
  expect(kept).not.toContain('multiple');
});

test('A report is opened again while its answer runs: the first question goes on', async ({
  page,
}) => {
  await openAsNewUser(page, '/reports/RPT000124');
  // The answer waits here: on the fakes it ends before the user can leave the report.
  await page.route('**/api/conversations', (route) => route.fulfill({ json: { items: [] } }));
  await page.route('**/api/conversations/*', async (route) => {
    const reply = await route.fetch();
    const body = (await reply.json()) as { turns: object[] };
    const [turn] = body.turns;
    const stripped = { status: 'running', blocks: [], sources: [], checks: null };
    await route.fulfill({ json: { ...body, turns: [{ ...turn, ...stripped }] } });
  });
  await ask(page, FIRST);
  await page.getByRole('link', { name: 'Back to reports' }).click();
  await page.goBack();
  // The stream gives the answer from its first event.
  await expect(questions(page)).toHaveText([FIRST]);
  await expect(page.getByTestId('asked-answer').getByTestId('saved')).toBeVisible();
});

test('The deleted conversation of a report: the open report closes it, for good', async ({ page }) => {
  await openAsNewUser(page, '/reports/RPT000124');
  await ask(page, FIRST);
  // The list of the conversations is on the screen "Ask".
  const report = page.url();
  await page.getByRole('link', { name: 'Ask', exact: true }).click();
  await expect(page.getByTestId('conversations').getByTestId('delete')).toHaveCount(1);
  await page.getByTestId('conversations').getByTestId('delete').click();
  await page.getByTestId('delete-yes').click();
  await expect(page.getByTestId('no-conversations')).toBeVisible();

  await page.goto(report);
  await expect(page.getByTestId('report-title')).toBeVisible();
  await expect(page.getByTestId('asked-loading')).toHaveCount(0);
  await expect(questions(page)).toHaveCount(0);
});
