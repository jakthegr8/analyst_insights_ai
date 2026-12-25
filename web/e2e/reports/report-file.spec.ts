import type { Response } from '@playwright/test';

import { expect, test } from '../support/app';
import { open } from './open';

test('A report is opened a second time: the server sends no file, and the viewer shows the kept one', async ({
  page,
}) => {
  const replies: Response[] = [];
  page.on('response', (reply) => {
    if (reply.url().endsWith('/api/reports/RPT000125/file')) replies.push(reply);
  });
  const firstPage = page.locator('.pdfViewer .page[data-page-number="1"]');

  await open(page, '/reports/RPT000125');
  await expect(page.getByTestId('viewer-page')).toHaveText('· page 1 of 4');
  await expect(firstPage).toContainText('Notes from the investor day');

  // To the newer report and back, in one page: the memory of the page lasts.
  await page.getByTestId('newer-report').click();
  await expect(page.getByTestId('viewer-page')).toHaveText('· page 1 of 2');
  await page.goBack();
  await expect(page.getByTestId('viewer-page')).toHaveText('· page 1 of 4');
  await expect(firstPage).toContainText('Notes from the investor day');

  expect(replies.map((reply) => reply.status())).toEqual([200, 304]);
  const [first, second] = replies;
  expect(await second.request().headerValue('If-None-Match')).toBe(await first.headerValue('ETag'));
  expect(await second.headerValue('Cache-Control')).toBe('no-store');
  expect((await first.request().sizes()).responseBodySize).toBeGreaterThan(1000);
  expect((await second.request().sizes()).responseBodySize).toBe(0);
});
