import { expect, test } from '../support/app';
import { ask, openAs } from './server';

test('The end-to-end run: sign-in, ask, one report, both searches and coverage', async ({
  page,
}) => {
  await test.step('Sign-in', async () => {
    await page.goto('/#/ask');
    await expect(page.getByTestId('sign-in-form')).toBeVisible();
    await openAs(page, 'p04');
    await expect(page.locator('[data-screen]')).toHaveAttribute('data-screen', 'ask');
  });

  await test.step('An answered question with a citation', async () => {
    await ask(page, 'What drives grain carloads at ZZRL?');
    await page.getByTestId('citation').first().click();
    await expect(page.getByTestId('source').first()).toBeFocused();
    await expect(page.getByTestId('quote').first()).toContainText(/carloads/i);
  });

  await test.step('A restricted company: a decline, and no value', async () => {
    await ask(page, 'What is our view on ZZBK?');
    const turn = page.getByTestId('turn').first();
    await expect(turn.getByTestId('decline')).toContainText('Restricted: ZZBK.');
    await expect(turn.getByTestId('block')).toHaveCount(0);
  });

  await test.step('A question on one report, then on all reports', async () => {
    const question = 'How many new locomotives did the company order?';
    await page.goto('/#/reports/RPT000124');
    const box = page.getByTestId('report-ask');
    await box.getByRole('textbox').fill(question);
    await box.getByRole('textbox').press('Enter');
    await expect(box.getByTestId('decline')).toContainText('This report does not cover that.');
    await box.getByTestId('ask-all-reports').click();
    await expect(page).toHaveURL(/#\/ask$/);
    await expect(page.getByTestId('asked').first()).toHaveText(question);
    await expect(page.getByTestId('saved').first()).toBeVisible();
  });

  await test.step('The search by attributes', async () => {
    await page.goto('/#/reports');
    await page.getByTestId('filter-from').fill('2025-09-26');
    await page.getByTestId('filter-to').fill('2025-09-26');
    await page.getByTestId('search').click();
    await expect(page.getByTestId('report-row')).toHaveCount(1);
    await expect(page.getByTestId('report-row')).toContainText('Target raised');
  });

  await test.step('The search by topic: a result opens its report', async () => {
    await page.getByTestId('topic').fill('grain harvest');
    await page.getByTestId('search-topic').click();
    await page.getByTestId('report-hit').first().getByRole('link').click();
    await expect(page).toHaveURL(/#\/reports\/RPT000124/);
    await expect(page.getByTestId('report-title')).toContainText('Target raised');
  });

  await test.step('The coverage screen with a restricted row', async () => {
    await page.goto('/#/coverage');
    const row = page.getByTestId('coverage-row').filter({ hasText: 'Sample Bank Co.' });
    await expect(row).toContainText('Restricted');
    await expect(row.getByText('Not shown')).toHaveCount(4);
    await expect(
      page.getByTestId('coverage-row').filter({ hasText: 'Sample Rail Co.' }),
    ).toContainText('38.00');
  });
});
