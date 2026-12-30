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

test('A guide has a contents list and a copy button on each block of code', async ({
  page,
  context,
}) => {
  await context.grantPermissions(['clipboard-read', 'clipboard-write']);
  await page.goto('/guides/mcp.html');
  const { origin } = new URL(page.url());
  const blocks = await page.locator('main pre').count();
  await expect(page.getByRole('button', { name: 'Copy' })).toHaveCount(blocks);
  await page.getByRole('button', { name: 'Copy' }).first().click();
  await expect(page.getByRole('status').first()).toHaveText('Copied');
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(`${origin}/mcp`);

  await page.evaluate(() => {
    navigator.clipboard.writeText = () => Promise.reject(new Error('refused'));
  });
  await page.getByRole('button', { name: 'Copy' }).first().click();
  await expect(page.getByRole('status').first()).toHaveText(
    'Not copied. Select the text and copy it.',
  );

  const contents = page.getByRole('navigation', { name: 'Contents' });
  await contents.getByRole('link', { name: '3. The tools' }).click();
  await expect(page.getByRole('heading', { name: '3. The tools' })).toBeInViewport();
  await page.getByRole('link', { name: 'Back to the application' }).click();
  await expect(page.getByTestId('sign-in-form')).toBeVisible();
});

test('A guide shows no copy button when script is off', async ({ browser, baseURL }) => {
  const context = await browser.newContext({ javaScriptEnabled: false });
  const page = await context.newPage();
  await page.goto(`${baseURL}/guides/mcp.html`);
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
  await expect(page.getByRole('button')).toHaveCount(0);
  await context.close();
});

test('The guides need no sign-in', async ({ request }) => {
  for (const name of ['mcp', 'api']) {
    expect((await request.get(`/guides/${name}.html`)).status()).toBe(200);
  }
});
