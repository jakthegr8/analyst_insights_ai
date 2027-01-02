import { accessibilityFindings } from '../ask/accessibility';
import { expect, test } from '../support/app';
import { open } from './open';

test('The companies of a quarter, and a company of my names with no report', async ({ page }) => {
  await open(page, '/results');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Results');
  await expect(page.getByTestId('headline')).toHaveText('Q2 2025 results: 2 companies with a report');
  await page.getByRole('button', { name: 'Read first (2)' }).click();
  await expect(page.getByTestId('read-first').first()).toContainText('Sample Zinc Co. Guidance lowered.');
  expect(await accessibilityFindings(page)).toEqual([]);
  await page.getByRole('button', { name: 'Guidance raised (1)' }).click();
  await expect(page.getByTestId('results-row')).toHaveCount(1);
  expect(await accessibilityFindings(page)).toEqual([]);

  const saved = page.waitForEvent('download');
  await page.getByTestId('download').click();
  expect((await saved).suggestedFilename()).toBe('results-2025-Q2.csv');

  await page.getByRole('button', { name: 'All companies (2)' }).click();
  await page.getByTestId('results-mine').selectOption('My names');
  await expect(page.getByTestId('results-row').last()).toContainText('No report yet');
  await expect(page.getByTestId('restricted')).toContainText('ZZPL');
  await expect(page).toHaveURL(/mine=true/);

  await page.getByTestId('results-quarter').selectOption('Q1 2025');
  await expect(page.getByTestId('headline')).toContainText('Q1 2025 results');
});

test('The way back from a company and its report keeps the choices', async ({ page }) => {
  await open(page, '/results');
  await page.getByTestId('sort-eps').click();
  await expect(page.locator('th[aria-sort="descending"]')).toContainText('EPS against ours');
  await page.getByTestId('results-find').fill('rail');
  await expect(page.getByTestId('results-row')).toHaveCount(1);
  await expect(page).toHaveURL(/sort=eps-descending&find=rail/);

  await page.getByTestId('results-row').getByRole('link').first().click();
  await expect(page.getByTestId('results-source')).toBeVisible();
  await page.getByTestId('back').click();
  await expect(page.getByTestId('results-find')).toHaveValue('rail');
  await expect(page.getByTestId('results-row')).toHaveCount(1);
  await expect(page.locator('th[aria-sort="descending"]')).toContainText('EPS against ours');
});

test('The source stays beside the figures at 1180 pixels, and a narrow window leads to it', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1180, height: 720 });
  await open(page, '/results/RPT000124');
  const number = page.getByTestId('watch').getByTestId('cite').first();
  await number.click();
  await expect(page.getByTestId('results-quote')).toBeInViewport();
  await expect(number).toBeInViewport();
  await expect(page.getByTestId('to-figures')).toHaveCount(0);

  await page.setViewportSize({ width: 800, height: 720 });
  await number.click();
  await expect(page.getByTestId('results-source')).toBeFocused();
  await expect(page.getByTestId('results-quote')).toBeInViewport();
  await page.getByTestId('to-figures').click();
  await expect(number).toBeFocused();
  await expect(number).toBeInViewport();
});

test('A source number is chosen', async ({ page }) => {
  await open(page, '/results/RPT000124');
  await page.getByTestId('watch').getByTestId('cite').first().click();
  await expect(page.getByTestId('results-quote')).toHaveText(
    'The wage talks of early 2026 are the second risk.',
  );
  expect(await accessibilityFindings(page)).toEqual([]);
  await page.getByTestId('open-source').click();
  await expect(page).toHaveURL(/reports\/RPT000124\?page=2/);
  await expect(page.getByTestId('viewer-page')).toContainText('page 2 of');
  await expect(page.locator('.highlight').first()).toBeVisible();
});

test('A section with nothing in it', async ({ page }) => {
  await open(page, '/results/RPT000401');
  await expect(page.getByTestId('figures')).toBeVisible();
  for (const section of ['segments', 'guidance', 'history', 'one-off', 'conflict']) {
    await expect(page.getByTestId(section)).toHaveCount(0);
  }
});

test('Another quarter of the company, a chart and a report that is restricted', async ({ page }) => {
  await open(page, '/results/RPT000124');
  await page.getByRole('button', { name: 'EPS, Q1 2025: $0.53' }).hover();
  await expect(page.getByTestId('chart-value')).toHaveText(['858', '$0.53', '36.8%', '104']);
  await page.getByTestId('company-quarter').selectOption('Q1 2025');
  await expect(page.getByTestId('headline')).toHaveText('Sample Rail Co. (ZZRL), Q1 2025 results');
  await page.goto('/#/results/RPT000301');
  await expect(page.getByTestId('not-available')).toBeVisible();
  await expect(page.locator('main')).not.toContainText('Sample Bank');
});

test('A question on the results is asked of the report', async ({ page }) => {
  await open(page, '/results/RPT000124');
  const sent = page.waitForRequest((r) => r.method() === 'POST' && r.url().endsWith('/api/turns'));
  await page.getByTestId('question').fill('What is the price target?');
  await page.keyboard.press('Enter');
  expect((await sent).postDataJSON()).toMatchObject({ scope: { document_id: 'RPT000124' } });
  await expect(page.getByTestId('results-ask').locator('aia-turn').last()).toContainText('$38.00');
});

test('A company with a release and no report', async ({ page }) => {
  await open(page, '/results?quarter=2025-Q1');
  await expect(page.getByTestId('headline')).toHaveText(
    'Q1 2025 results: 1 company with a report, 1 with a company release only',
  );
  await page.getByLabel('Show').selectOption('Company release only (1)');
  await expect(page.getByTestId('results-row')).toHaveCount(1);
  await expect(page.getByTestId('release')).toHaveText('Company release');
  expect(await accessibilityFindings(page)).toEqual([]);

  await page.getByRole('link', { name: 'Sample Rail Holdings Co.' }).click();
  await expect(page.getByTestId('from-release')).toContainText('No analyst wrote it');
  await expect(page.getByTestId('figures')).not.toContainText('Consensus');
  await expect(page.getByTestId('open-source')).toHaveAttribute(
    'href',
    /^https:\/\/www\.sec\.gov\//,
  );
  await expect(page.getByTestId('results-ask')).toHaveCount(0);
  expect(await accessibilityFindings(page)).toEqual([]);
});

test('A company with a release and a report', async ({ page }) => {
  await open(page, '/results/RPT000124');
  await page.getByTestId('to-release').click();
  await expect(page.getByTestId('from-release')).toBeVisible();
  await expect(page.getByTestId('company-quarter').locator('option:checked')).toHaveText('Q2 2025');
});
