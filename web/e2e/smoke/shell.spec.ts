import { expect, SCREENS, test } from '../support/app';

test('the application starts on the fakes and serves the front end', async ({ request }) => {
  const health = await request.get('/healthz');
  expect(health.status()).toBe(200);
  expect(await health.json()).toEqual({ status: 'ok' });

  const page = await request.get('/');
  expect(page.headers()['content-type']).toContain('text/html');
  expect(page.headers()['content-security-policy']).toContain("script-src 'self'");
  expect(await page.text()).toContain('<aia-root>');
});

test('the shell loads and every screen opens, with no CSP violation', async ({
  page,
  baseURL,
}) => {
  const otherHosts: string[] = [];
  page.on('request', (request) => {
    const url = new URL(request.url());
    if (!['data:', 'blob:'].includes(url.protocol) && url.origin !== baseURL) {
      otherHosts.push(request.url());
    }
  });

  await page.goto('/');
  await expect(page).toHaveTitle('Analyst Insights AI');
  await expect(page.locator('aia-shell')).toBeVisible();
  // With no session, the guard sends every screen to the sign-in screen.
  await expect(page.locator('[data-screen]')).toHaveAttribute('data-screen', 'sign-in');

  await page.goto(`/dev/login?as=p01&next=${encodeURIComponent('/#/ask')}`);
  await expect(page).toHaveURL(/#\/ask$/);

  for (const [route, screen] of SCREENS) {
    if (screen === 'sign-in') continue; // a signed-in user is sent on to the ask screen
    await page.goto(`/#${route}`);
    await expect(page.locator('[data-screen]')).toHaveAttribute('data-screen', screen);
  }

  await page.getByRole('link', { name: 'Coverage and ratings' }).click();
  await expect(page.locator('[data-screen]')).toHaveAttribute('data-screen', 'coverage');

  // The one font comes from this host, and nothing is asked of another host.
  await page.evaluate(() => document.fonts.ready);
  expect(await page.evaluate(() => document.fonts.check('16px "Source Sans 3"'))).toBe(true);
  expect(otherHosts).toEqual([]);
});

test('an inline script is refused, and the console check sees it', async ({
  page,
  cspViolations,
}) => {
  await page.goto('/');
  await page.evaluate(() => {
    const script = document.createElement('script');
    script.textContent = 'window.name = "inline script ran"';
    document.head.append(script);
  });
  await expect.poll(() => cspViolations.length).toBeGreaterThan(0);
  expect(await page.evaluate(() => window.name)).toBe('');
  cspViolations.length = 0; // caused on purpose
});
