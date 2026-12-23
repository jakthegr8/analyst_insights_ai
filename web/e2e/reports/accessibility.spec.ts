import {
  COVERAGE,
  FACETS,
  HIT,
  MY_LIST,
  RATES_ITEM,
  REPORT,
  TURN,
} from '../../src/app/shared/report-viewer/sample-replies';
import { accessibilityFindings } from '../ask/accessibility';
import { expect, test } from '../support/app';
import { answerForTheServer, pdf, turnReplies } from './server';

// The server is answered for here: move this test to the real server when S4 to S6 are done.
test('The automated check: report, search and coverage have no accessibility finding', async ({
  page,
}) => {
  await answerForTheServer(page, {
    'GET /api/reports/RPT000123': REPORT,
    'GET /api/reports/RPT000123/file': pdf('RPT000123'),
    'GET /api/reports/facets': FACETS,
    'GET /api/reports': { total: 41, page: 1, page_size: 20, items: [RATES_ITEM] },
    'GET /api/coverage': COVERAGE,
    'GET /api/my-list': MY_LIST,
    ...turnReplies({ ...TURN, blocks: [HIT] }),
  });
  await page.goto('/#/reports/RPT000123');
  await expect(page.getByTestId('viewer-page')).toHaveText('· page 1 of 5');
  // The library keeps its own toolbar and dialogs in the page. Nobody can see or reach them, but
  // the scan reads their colours.
  const controls = page.locator('ngx-extended-pdf-viewer').locator('button, input, select, a');
  await expect(controls.filter({ visible: true })).toHaveCount(0);
  const findings = await accessibilityFindings(page);
  expect(findings.filter((finding) => !finding.includes('data-l10n-id="pdfjs-'))).toEqual([]);

  await page.goto('/#/reports');
  await page.getByLabel('Topic', { exact: true }).fill('grain volume risk');
  await page.keyboard.press('Enter');
  await expect(page.getByTestId('report-hit')).toBeVisible();
  expect(await accessibilityFindings(page)).toEqual([]);

  await page.goto('/#/coverage');
  await expect(page.getByTestId('my-name')).toBeVisible();
  await expect(page.getByTestId('coverage-row')).toHaveCount(2);
  expect(await accessibilityFindings(page)).toEqual([]);
});
