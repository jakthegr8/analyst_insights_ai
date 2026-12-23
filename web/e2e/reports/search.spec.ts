import { expect, test } from '../support/app';
import { open, sentTurns } from './open';

test('By attributes: a company from the type-ahead and a type filter the list', async ({ page }) => {
  await open(page, '/reports');
  await expect(page.getByTestId('report-row')).toHaveCount(5);

  // With the keyboard only: the arrow keys and Enter choose the company.
  await page.getByLabel('Company or ticker').focus();
  await page.keyboard.type('ZZRL');
  await expect(page.locator('mat-option')).toHaveText('Sample Rail Co. (ZZRL)');
  await page.keyboard.press('ArrowDown');
  await page.keyboard.press('Enter');
  await expect(page.getByLabel('Company or ticker')).toHaveValue('Sample Rail Co.');
  await page.getByLabel('Report type').selectOption('Company report');
  await page.getByTestId('search').click();
  await expect(page.getByTestId('count')).toHaveText('2 reports, newest first');
  await expect(page.getByTestId('report-row')).toHaveText([/26 Sep 2025/, /7 Aug 2025/]);

  await page.getByRole('link', { name: 'ZZRL: Notes from the investor day' }).click();
  await expect(page).toHaveURL(/#\/reports\/RPT000125$/);
});

test.describe('14 hours ahead of UTC', () => {
  // The newest hour of a sample report is 12:00 UTC: 10 hours ahead, that is still the same day.
  // The unit tests hold the time of the specification.
  test.use({ timezoneId: 'Pacific/Kiritimati' });

  test('A browser in another time zone: the table and the filter keep to UTC', async ({ page }) => {
    await open(page, '/reports');
    const report = page.getByTestId('report-row').filter({ hasText: 'Notes from the investor day' });
    await expect(report).toContainText('7 Aug 2025');
    await page.getByTestId('filter-from').fill('2025-08-07');
    await page.getByTestId('filter-to').fill('2025-08-07');
    await page.getByTestId('search').click();
    await expect(page.getByTestId('report-row')).toHaveCount(1);
    await expect(report).toBeVisible();
  });
});

test('Only FICC reports: the filter lists a report with no company', async ({ page }) => {
  await open(page, '/reports');
  await page.getByLabel('Research area').selectOption('FICC');
  await page.getByTestId('search').click();
  await expect(page.getByTestId('report-row')).toHaveCount(1);
  await expect(page.getByTestId('report-row')).toContainText('Rates note');
  await expect(page.getByTestId('report-row').locator('td').nth(1)).toHaveText('');
});

test('No result: the filters stay', async ({ page }) => {
  await open(page, '/reports');
  await page.getByLabel('Report type').selectOption('Rates note');
  await page.getByLabel('Research area').selectOption('Equity');
  await page.getByTestId('search').click();
  await expect(page.getByTestId('count')).toHaveText('No report matches.');
  await expect(page.getByLabel('Research area').locator('option:checked')).toHaveText('Equity');
});

test('By topic: a result opens the report at the page of the passage', async ({ page }) => {
  const sent = sentTurns(page);
  await open(page, '/reports', 'p02');
  await page.getByLabel('Topic', { exact: true }).fill('grain harvest risk');
  await page.keyboard.press('Enter');
  const hit = page.getByTestId('report-hit');
  await expect(hit).toHaveCount(1);
  await expect(hit.locator('mark')).not.toBeEmpty();
  await expect(hit.getByTestId('relevance')).toContainText(/[234]\.\d of 4/);
  expect(sent).toEqual([
    { origin: 'search', action: 'topic_search', question: 'grain harvest risk' },
  ]);
  await hit.getByRole('link').click();
  await expect(page).toHaveURL(/#\/reports\/RPT000124\?page=\d$/);
  await expect(page.getByTestId('viewer-marked')).toBeVisible();
});

test('No result: a topic that no report covers', async ({ page }) => {
  await open(page, '/reports', 'p02');
  await page.getByLabel('Topic', { exact: true }).fill('zebra umbrella');
  await page.keyboard.press('Enter');
  await expect(page.getByTestId('topic-empty')).toHaveText('No report matches.');
  await expect(page.getByLabel('Topic', { exact: true })).toHaveValue('zebra umbrella');
});
