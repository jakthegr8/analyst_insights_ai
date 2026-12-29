import { accessibilityFindings } from '../ask/accessibility';
import { openAs } from '../ask/server';
import { expect, test } from '../support/app';

test('The guides open from the side bar', async ({ page, context }) => {
  await openAs(page, 'p01', '/chat');
  const opened = context.waitForEvent('page');
  await page.getByTestId('guides').click();
  const guide = await opened;
  await expect(guide.getByRole('heading', { level: 1 })).toHaveText('The tools for AI agents (MCP)');
  const { origin } = new URL(page.url());
  await expect(guide.locator('main pre').first()).toHaveText(`${origin}/mcp`);
  await expect(guide.locator('main')).not.toContainText('<your application>');
  expect(await accessibilityFindings(guide)).toEqual([]);

  await guide.getByRole('navigation').getByRole('link', { name: 'HTTP API' }).click();
  await expect(guide.getByRole('heading', { level: 1 })).toHaveText('The HTTP API');
  await expect(guide.locator('main')).toContainText(`APP="${origin}"`);
  expect(await accessibilityFindings(guide)).toEqual([]);
});

test('The guides need no sign-in', async ({ request }) => {
  for (const name of ['mcp', 'api']) {
    expect((await request.get(`/guides/${name}.html`)).status()).toBe(200);
  }
});
