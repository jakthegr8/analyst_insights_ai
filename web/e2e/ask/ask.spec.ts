import type { Page } from '@playwright/test';

import {
  askAllReports,
  block,
  clarify,
  notice,
  QUESTION,
  session,
  source,
  turn,
} from '../../src/app/shared/answer/samples';
import { expect, test } from '../support/app';
import { accessibilityFindings } from './accessibility';
import { answerForTheServer } from './server';

async function ask(page: Page): Promise<void> {
  await page.getByTestId('question').fill(QUESTION);
  await page.getByTestId('question').press('Enter');
}

// Answers for the server: move to the real server when its routes exist.
test('A deep link without a session: sign-in, then the wanted screen', async ({ page }) => {
  await answerForTheServer(page, { session: null });
  await page.goto('/#/reports/RPT000123');
  await expect(page).toHaveURL(/#\/sign-in/);
  await expect(page.getByTestId('capability')).toHaveCount(6);
  await expect(page.getByTestId('navigation')).toHaveCount(0);
  await page.getByTestId('user-name').fill('P01');
  await page.getByTestId('password').fill('sample');
  await page.getByTestId('sign-in').click();
  await expect(page).toHaveURL(/#\/reports\/RPT000123$/);
  await expect(page.locator('[data-screen]')).toHaveAttribute('data-screen', 'report');
  await expect(page.getByTestId('user')).toHaveText(/Analyst A\s+· Sell side/);
});

test('The real session routes: development sign-in, sign-out and a refused sign-in', async ({
  page,
}) => {
  await page.goto(`/dev/login?as=P01&next=${encodeURIComponent('/#/ask')}`);
  await expect(page.getByTestId('user')).not.toBeEmpty();
  await expect(page.locator('[data-screen]')).toHaveAttribute('data-screen', 'ask');
  await page.getByTestId('sign-out').click();
  await page.getByTestId('user-name').fill('P01');
  await page.getByTestId('password').fill('not the password');
  await page.getByTestId('sign-in').click();
  await expect(page.getByTestId('message')).toHaveText(
    'The user name or the password is not correct.',
  );
  await page.reload();
  await expect(page.getByTestId('user')).toHaveCount(0);
});

// Answers for the server: move to the real server when its routes exist.
test('The session ends during use: the sign-in screen says so', async ({ page }) => {
  const server = await answerForTheServer(page);
  await page.goto('/#/ask');
  await expect(page.getByTestId('no-conversations')).toHaveText('No earlier conversations.');
  server.session = null;
  await ask(page);
  await expect(page.getByTestId('session-ended')).toHaveText('Your session ended. Sign in again.');
  await expect(page.getByTestId('user')).toHaveCount(0);
});

// Answers for the server: move to the real server when its routes exist.
test('A temporary password: the change form opens the application', async ({ page }) => {
  const server = await answerForTheServer(page, {
    session: { ...session, must_change_password: true },
  });
  await page.goto('/#/ask');
  await expect(page.getByTestId('change-password')).toBeDisabled();
  await page.getByTestId('current-password').fill('sample');
  await page.getByTestId('new-password').fill('a sample text');
  await page.getByTestId('repeated-password').fill('a sample text');
  await page.getByTestId('change-password').click();
  await expect(page).toHaveURL(/#\/ask$/);
  expect(server.sent).toEqual([
    {
      call: 'POST /api/session/password',
      body: { current_password: 'sample', new_password: 'a sample text' },
    },
  ]);
});

// Answers for the server: move to the real server when its routes exist.
test('Sign-out: the session ends and the sign-in screen shows', async ({ page }) => {
  const server = await answerForTheServer(page);
  await page.goto('/#/ask');
  await page.getByTestId('sign-out').click();
  await expect(page.getByTestId('sign-in-form')).toBeVisible();
  expect(server.sent.map(({ call }) => call)).toEqual(['DELETE /api/session']);
});

// Answers for the server: move to the real server when its routes exist.
test('The turn ends: the answer, its source, the checks, the copy and the feedback', async ({
  page,
  context,
}) => {
  await context.grantPermissions(['clipboard-read', 'clipboard-write']);
  const server = await answerForTheServer(page, {
    turn: turn({
      blocks: [block({ labels: ['stale_number'] }), notice],
      sources: [
        source({
          current: {
            rating_name: 'Rating 2',
            price_target: 38.5,
            currency: 'USD',
            as_of: '2025-10-02',
          },
        }),
      ],
    }),
  });
  await page.goto('/#/ask');
  await ask(page);
  await expect(page.getByTestId('text')).toHaveText(block().text);
  await expect(page.getByTestId('block-label')).toHaveText('Newer value on the coverage list');
  await expect(page.getByTestId('current')).toContainText('USD 38.50, as of 2 Oct 2025');
  await expect(page.getByTestId('notice')).toHaveText(notice.text);
  await expect(page.getByTestId('saved')).toContainText('26 Sep 2025, 09:15 UTC');
  await expect(page.getByTestId('checks')).toContainText('4 of 5');
  await expect(page.getByTestId('conversations').getByRole('button')).toHaveCount(1);
  expect(server.asked).toEqual([
    { origin: 'ask', conversation_id: null, question: QUESTION, scope: null },
  ]);

  await page.getByTestId('copy').click();
  const copied = await page.evaluate(() => navigator.clipboard.readText());
  expect(copied.split('\n')[0]).toBe(turn().label);
  await page.getByTestId('thumbs-down').click();
  await page.getByTestId('reason').selectOption({ label: 'Wrong source' });
  await page.getByTestId('send-feedback').click();
  await expect.poll(() => server.sent.length).toBe(2);
  expect(server.sent[0].call).toMatch(/copy$/);
  expect(server.sent[1].body).toEqual({ rating: 'down', reason: 'wrong_source', comment: null });
});

// Answers for the server: move to the real server when its routes exist.
test('A sentence with markup: shows as text and runs no script', async ({ page }) => {
  const text = '<img src=x onerror=alert(1)>';
  let alerts = 0;
  page.on('dialog', (dialog) => {
    alerts += 1;
    void dialog.dismiss();
  });
  await answerForTheServer(page, { turn: turn({ blocks: [block({ text })] }) });
  await page.goto('/#/ask');
  await ask(page);
  await expect(page.getByTestId('text')).toHaveText(text);
  await expect(page.locator('img')).toHaveCount(0);
  expect(alerts).toBe(0);
});

// Answers for the server: move to the real server when its routes exist.
test('A clarification: a click asks again with the company', async ({ page }) => {
  const declined = { status: 'declined' as const, blocks: [], sources: [] };
  const server = await answerForTheServer(page, { turn: turn({ ...declined, decline: clarify }) });
  await page.goto('/#/ask');
  await ask(page);
  await expect(page.getByTestId('decline')).toContainText('No answer shown');
  await page.getByTestId('option').first().click();
  await expect.poll(() => server.asked.length).toBe(2);
  expect(server.asked[1]).toMatchObject({ question: QUESTION, company_key: 'ZZRL:XZZA' });
});

// Answers for the server: move to the real server when its routes exist.
test('From a report to all reports: the question goes out with no scope', async ({ page }) => {
  const server = await answerForTheServer(page, {
    turn: turn({
      status: 'declined',
      blocks: [],
      sources: [],
      decline: askAllReports,
      scope: { document_id: 'RPT000123' },
    }),
  });
  await page.goto('/#/ask');
  await expect(page.getByTestId('scope')).toContainText('All reports · 208');
  await ask(page);
  await page.getByTestId('ask-all-reports').click();
  await expect.poll(() => server.asked.length).toBe(2);
  expect(server.asked[1]).toMatchObject({ question: QUESTION });
  expect(server.asked[1]['scope']).toBeUndefined();
});

// Answers for the server: move to the real server when its routes exist.
test('Keyboard only: sign in, ask, open a source and open the report', async ({ page }) => {
  await answerForTheServer(page, { session: null });
  await page.goto('/#/ask');
  await expect(page.getByTestId('sign-in-form')).toBeVisible();

  /** Presses Tab until the part has the focus, and checks that the focus is visible. */
  const reach = async (id: string) => {
    const part = page.getByTestId(id).first();
    await expect(part).toBeVisible();
    for (let presses = 0; presses < 40; presses += 1) {
      if (await part.evaluate((element) => element === document.activeElement)) break;
      await page.keyboard.press('Tab');
    }
    await expect(part).toBeFocused();
    expect(await part.evaluate((element) => getComputedStyle(element).outlineStyle)).toBe('solid');
  };

  await reach('user-name');
  await page.keyboard.type('P01');
  await reach('password');
  await page.keyboard.type('sample');
  await page.keyboard.press('Enter');
  await reach('question');
  await page.keyboard.type('What is our target on Sam');
  await expect(page.getByTestId('companies')).toBeVisible();
  await page.keyboard.press('ArrowDown');
  await page.keyboard.press('Enter');
  await expect(page.getByTestId('question')).toHaveValue(
    'What is our target on Sample Rail Co. (ZZRL) ',
  );
  await page.keyboard.press('Enter');
  await reach('citation');
  await page.keyboard.press('Enter');
  await expect(page.getByTestId('source').first()).toBeFocused();
  await reach('open-report');
  await page.keyboard.press('Enter');
  await expect(page).toHaveURL(/#\/reports\/RPT000123\?page=3$/);
});

// Answers for the server: move to the real server when its routes exist.
test('The automated check: sign-in and ask have no accessibility finding', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  const server = await answerForTheServer(page, { session: null });
  await page.goto('/#/sign-in');
  await expect(page.getByTestId('capability')).toHaveCount(6);
  expect(await accessibilityFindings(page)).toEqual([]);

  server.session = { ...session, must_change_password: true };
  await page.reload();
  await expect(page.getByTestId('change-form')).toBeVisible();
  expect(await accessibilityFindings(page)).toEqual([]);

  server.session = session;
  await page.goto('/#/ask');
  await page.reload();
  await ask(page);
  await page.getByTestId('citation').first().click();
  await page.getByTestId('thumbs-down').click();
  await expect(page.getByTestId('feedback-form')).toBeVisible();
  expect(await accessibilityFindings(page)).toEqual([]);

  // The scan itself finds a text with a low contrast and a control with no name.
  await page.evaluate(() => {
    const button = document.createElement('button');
    const text = document.createElement('p');
    text.textContent = 'grey on white';
    text.style.color = '#cccccc';
    document.querySelector('main')?.prepend(button, text);
  });
  expect(await accessibilityFindings(page)).toEqual([
    expect.stringContaining('grey on white'),
    'no name: button',
  ]);
});
