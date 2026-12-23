import { accessibilityFindings } from '../ask/accessibility';
import { expect, test } from '../support/app';
import { open } from './open';

test('The automated check: report, search and coverage have no accessibility finding', async ({
  page,
}) => {
  await open(page, '/reports/RPT000125', 'p02');
  await expect(page.getByTestId('viewer-page')).toHaveText('· page 1 of 4');
  expect(await accessibilityFindings(page)).toEqual([]);

  await page.goto('/#/reports');
  await page.getByLabel('Topic', { exact: true }).fill('grain harvest risk');
  await page.keyboard.press('Enter');
  await expect(page.getByTestId('report-hit')).toBeVisible();
  expect(await accessibilityFindings(page)).toEqual([]);

  await page.goto('/#/coverage');
  await expect(page.getByTestId('my-names')).toBeVisible();
  await expect(page.getByTestId('coverage-row')).toHaveCount(5);
  expect(await accessibilityFindings(page)).toEqual([]);
});
