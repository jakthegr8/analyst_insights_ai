import { block, eventsOf, turn } from '../../src/app/shared/answer/samples';
import { expect, test } from '../support/app';
import { accessibilityFindings } from './accessibility';
import { ask, openAs } from './server';

// The server takes 10 questions a minute for each user: p03 has 9 here, p04 has 2, and p01 has
// 1, a question of the brief.

test('The session ends during use: the sign-in screen says so', async ({ page, context }) => {
  await openAs(page, 'p03');
  // A request of the opening screen would end the session before the question is typed.
  await page.waitForLoadState('networkidle');
  await context.clearCookies();
  await page.getByTestId('question').fill('What drives grain carloads at ZZRL?');
  await page.getByTestId('question').press('Enter');
  await expect(page.getByTestId('session-ended')).toHaveText('Your session ended. Sign in again.');
  await expect(page.getByTestId('user')).toHaveCount(0);
});

test('The turn ends: the answer, its source, the checks, the copy and the feedback', async ({
  page,
  context,
}) => {
  await context.grantPermissions(['clipboard-read', 'clipboard-write']);
  const question = 'How did the margin and the target of ZZRL move?';
  await openAs(page, 'p03');
  await ask(page, question);
  await expect(page.getByTestId('text')).toHaveText([
    'The operating margin rose to 39% from 37% a year earlier.',
    'We raise our target to $36.00 from $34.00.',
  ]);
  await expect(page.getByTestId('block-label')).toHaveText('Newer value on the coverage list');
  await expect(page.getByTestId('current')).toContainText('USD 38.00, as of 26 Sep 2025');
  await expect(page.getByTestId('notice')).toHaveText(
    'One sentence was removed because it did not pass the checks.',
  );
  await expect(page.getByTestId('checks')).toContainText('2 of 3');
  await expect(page.getByTestId('conversations')).toContainText(question);

  const copyCall = page.waitForResponse(/\/copy$/);
  await page.getByTestId('copy').click();
  expect((await copyCall).status()).toBe(204);
  const copied = await page.evaluate(() => navigator.clipboard.readText());
  expect(copied.split('\n')[0]).toMatch(/^AI-generated summary, not a research report\./);

  await page.getByTestId('thumbs-down').click();
  await page.getByTestId('reason').selectOption({ label: 'Wrong source' });
  const feedbackCall = page.waitForResponse(/\/feedback$/);
  await page.getByTestId('send-feedback').click();
  const feedback = await feedbackCall;
  expect(feedback.status()).toBe(204);
  expect(feedback.request().postDataJSON()).toEqual({
    rating: 'down',
    reason: 'wrong_source',
    comment: null,
  });
});

test('A report that cannot be opened: a fixed text and no link', async ({ page }) => {
  await openAs(page, 'p03');
  await ask(page, 'What is our target on ZZRL and what drives it?');
  // RPT000123 names a restricted company in another passage. The sources of one report: one
  // box with its title, and a row for each passage.
  const report = page.getByTestId('source-report').first();
  await expect(report.locator('.title')).toHaveText(
    'ZZRL: Volume recovery supports a higher multiple',
  );
  const source = report.getByTestId('source').first();
  await page.getByTestId('citation').first().click();
  await expect(source).toBeFocused();
  await expect(page).toHaveURL(/#\/chat\?conversation=/);
  await expect(report.getByTestId('report-closed')).toHaveText(
    'This report cannot be opened. The passages above are the parts that the answer used.',
  );
  await expect(report.getByTestId('open-report')).toHaveCount(0);
  await expect(report.getByTestId('newer-report')).toBeVisible();
});

test('A narrow screen: the open list leaves the Ask button free', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 800 });
  await openAs(page, 'p03');
  const question = 'What are the risks on ZZRL';
  await page.getByTestId('question').pressSequentially(question);
  await expect(page.getByTestId('companies')).toBeVisible();
  await page.getByTestId('ask').click();
  await expect(page.getByTestId('asked')).toHaveText(question);
});

test('Back from a report: the conversation shows again and goes on', async ({ page }) => {
  const question = 'What drives grain carloads at ZZRL?';
  await openAs(page, 'p04');
  await ask(page, question);
  await page.getByTestId('open-report').first().click();
  await expect(page.getByTestId('report-title')).toBeVisible();
  for (const again of [() => page.goBack(), () => page.reload()]) {
    await again();
    await expect(page.getByTestId('asked')).toHaveText(question);
    await expect(page.getByTestId('source').first()).toBeVisible();
  }
  await ask(page, 'What are the risks on ZZRL?');
  await expect(page.getByTestId('asked')).toHaveText([question, 'What are the risks on ZZRL?']);
  // The server has both turns in the one conversation.
  await page.reload();
  await expect(page.getByTestId('asked')).toHaveText([question, 'What are the risks on ZZRL?']);
});

test('A sentence with markup: shows as text and runs no script', async ({ page }) => {
  const text = '<img src=x onerror=alert(1)>';
  let alerts = 0;
  page.on('dialog', (dialog) => {
    alerts += 1;
    void dialog.dismiss();
  });
  await openAs(page, 'p03');
  // Answered here: the server takes markup out of a sentence before it sends it.
  await page.route('**/api/turns/*/events', (route) => {
    const turn_id = route.request().url().split('/').at(-2);
    return route.fulfill({
      contentType: 'text/event-stream',
      body: eventsOf(turn({ turn_id, blocks: [block({ text })] }))
        .map(({ event, data }, at) => {
          return `id: ${at + 1}\nevent: ${event}\ndata: ${JSON.stringify(data)}\n\n`;
        })
        .join(''),
    });
  });
  await page.getByTestId('question').fill('Which carloads of ZZRL led the recovery?');
  await page.getByTestId('question').press('Enter');
  await expect(page.getByTestId('text')).toHaveText(text);
  await expect(page.locator('main img')).toHaveCount(0);
  expect(alerts).toBe(0);
});

test('A clarification: a click asks again with the company', async ({ page }) => {
  const question = 'What does Sample Rail say about grain carloads?';
  await openAs(page, 'p03');
  await ask(page, question);
  await expect(page.getByTestId('decline')).toContainText('Which one do you mean?');
  await page.getByTestId('option').filter({ hasText: 'ZZRL' }).click();
  await expect(page.getByTestId('asked')).toHaveText([question, question]);
  await expect(page.getByTestId('citation').first()).toBeVisible();
  await expect(page.getByTestId('source-line')).toContainText('Sample Rail Co. (ZZRL)');
});

test('From a report to all reports: the question goes out with no scope', async ({ page }) => {
  const question = 'How many new locomotives did the company order?';
  await openAs(page, 'p03', '/reports/RPT000124');
  const box = page.getByTestId('report-ask');
  await box.getByRole('textbox').fill(question);
  await box.getByRole('textbox').press('Enter');
  await expect(box.getByTestId('ask-all-reports')).toBeVisible();

  // The turn of the report is also a conversation of the ask screen.
  await page.goto('/#/chat');
  await page.getByTestId('conversations').getByRole('link', { name: question }).first().click();
  await expect(page.getByTestId('scope')).toContainText('All reports · 5');
  const call = page.waitForRequest(
    (request) => request.method() === 'POST' && request.url().endsWith('/api/turns'),
  );
  await page.getByTestId('ask-all-reports').click();
  const body = (await call).postDataJSON() as Record<string, unknown>;
  expect(body).toMatchObject({ question });
  expect(body['scope'] ?? null).toBeNull();
  await expect(page.getByTestId('decline').last()).toContainText('The published research');
});

test('The automated check: sign-in and ask have no accessibility finding', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.goto('/#/sign-in');
  await expect(page.getByTestId('capability')).toHaveCount(6);
  expect(await accessibilityFindings(page)).toEqual([]);

  await openAs(page, 'p03');
  await ask(page, 'What is the target of ZZRL after the September data?');
  await page.getByTestId('citation').first().click();
  await page.getByTestId('thumbs-down').click();
  await expect(page.getByTestId('feedback-form')).toBeVisible();
  expect(await accessibilityFindings(page)).toEqual([]);

  // The scan itself finds a control with no name.
  await page.evaluate(() => {
    document.querySelector('main')?.prepend(document.createElement('button'));
  });
  expect(await accessibilityFindings(page)).toEqual([expect.stringContaining('button-name')]);
});

/** The brief as the server gives it to the user of the page. */
async function briefOf(page: import('@playwright/test').Page) {
  const reply = await page.request.get('/api/brief');
  return (await reply.json()) as {
    items: { text: string; question: string | null }[];
    restricted: string[];
  };
}

test('The brief on the empty ask screen: the items of the reply in their order, each with its date', async ({
  page,
}) => {
  await openAs(page, 'p01'); // the companies of Analyst A are the "my names" of p01
  const panel = page.getByRole('region', { name: 'Latest on my names' });
  await expect(panel).toBeVisible();
  const { items, restricted } = await briefOf(page);
  expect(items.length).toBeGreaterThan(1);
  const shown = page.getByTestId('brief-item');
  await expect(shown.locator('p')).toHaveText(items.map((item) => item.text));
  const date = /^\d{1,2} [A-Z][a-z]{2} \d{4}$/;
  await expect(shown.locator('.meta')).toHaveText(items.map(() => date));
  await expect(shown.first()).toContainText('26 Sep 2025');
  // Under the starter questions, where the answer shows later.
  const starters = await page.getByTestId('starters').boundingBox();
  const brief = await panel.boundingBox();
  expect(brief!.y).toBeGreaterThan(starters!.y + starters!.height);
  expect(await accessibilityFindings(page)).toEqual([]);

  await test.step('A restricted name in the brief', async () => {
    expect(restricted).toEqual(['ZZPL']);
    await expect(page.getByTestId('brief-restricted')).toHaveText(['ZZPL: restricted, not shown']);
    await expect(panel).not.toContainText('Pipelines');
  });

  await shown.first().getByTestId('brief-report').click();
  await expect(page).toHaveURL(/#\/reports\/RPT000124$/);
  await expect(page.locator('[data-screen]')).toHaveAttribute('data-screen', 'report');
});

test('A question of the brief: it is asked as a starter question is, and the brief gives way to the answer', async ({
  page,
}) => {
  await openAs(page, 'p01');
  const chip = page.getByTestId('brief-question').first();
  const question = (await chip.textContent())!.trim();
  const sent = page.waitForRequest(
    (request) => request.method() === 'POST' && request.url().endsWith('/api/turns'),
  );
  await chip.click();
  expect((await sent).postDataJSON()).toMatchObject({ origin: 'ask', question, scope: null });
  await expect(page.getByTestId('asked')).toHaveText(question);
  // The chip left the screen: the focus is in the question box, as after a starter.
  await expect(page.getByTestId('question')).toBeFocused();

  await test.step('The brief gives way to an answer', async () => {
    await expect(page.getByTestId('brief')).toHaveCount(0);
    await page.getByTestId('new-conversation').click();
    await expect(page.getByTestId('brief-item').first()).toBeVisible();
  });
});

test('The list of the user is empty: one line, with a link to the coverage screen', async ({
  page,
}) => {
  await openAs(page, 'p03'); // no test puts a company on the list of p03
  const line = page.getByTestId('brief-empty');
  await expect(line).toContainText('Your list "My names" is empty.');
  await expect(page.getByTestId('brief-item')).toHaveCount(0);
  await line.getByRole('link').click();
  await expect(page.locator('[data-screen]')).toHaveAttribute('data-screen', 'coverage');
});

test('The brief cannot be loaded: the panel says so, and the rest of the screen works', async ({
  page,
}) => {
  await page.route('**/api/brief', (route) => route.fulfill({ status: 500, json: {} }));
  await openAs(page, 'p01');
  await expect(page.getByTestId('brief-failed')).toHaveText('The brief could not be loaded.');
  await expect(page.getByTestId('brief-item')).toHaveCount(0);
  await expect(page.getByTestId('load-failed')).toHaveCount(0);
  await expect(page.getByTestId('starters').getByRole('button').first()).toBeVisible();
  await page.getByTestId('question').fill('What drives grain carloads at ZZRL?');
  await expect(page.getByTestId('ask')).toHaveAttribute('aria-disabled', 'false');
});
