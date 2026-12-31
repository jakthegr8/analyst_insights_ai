import { openAs } from '../ask/server';
import { expect, test } from '../support/app';

// docs/specs/09-web-ui.md, "The first data of a screen is asked for early".
test('The first data is asked for before the click, and next to the session, once each', async ({
  page,
}) => {
  await openAs(page, 'p02', '/reports');
  await expect(page.getByTestId('report-row').first()).toBeVisible();
  const asked: string[] = [];
  page.on('request', (request) => {
    const { pathname } = new URL(request.url());
    if (['/api/session', '/api/results'].includes(pathname)) asked.push(pathname);
  });
  const link = page.getByRole('link', { name: 'Results', exact: true });
  await link.hover();
  await expect.poll(() => asked).toEqual(['/api/results']);
  await link.click();
  await expect(page.getByTestId('results-row').first()).toBeVisible();
  expect(asked).toEqual(['/api/results']);

  // The session waits: the list is asked for all the same.
  let reply!: () => void;
  const held = new Promise<void>((resolve) => (reply = resolve));
  await page.route('**/api/session', async (route) => {
    await held;
    await route.continue();
  });
  asked.length = 0;
  await page.reload({ waitUntil: 'commit' });
  await expect.poll(() => [...asked].sort()).toEqual(['/api/results', '/api/session']);
  await expect(page.getByTestId('results-row')).toHaveCount(0);
  // "A screen does not jump while it loads": the header does not wait for the session.
  await expect(page.getByTestId('crumb')).toBeVisible();
  reply();
  await expect(page.getByTestId('results-row').first()).toBeVisible();
  expect(asked).toHaveLength(2);
});
