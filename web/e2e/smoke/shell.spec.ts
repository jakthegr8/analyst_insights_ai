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

test('Before the application starts: the page says that it loads', async ({ page }) => {
  // The code of the application does not arrive.
  await page.route('**/main-*.js', (route) => route.abort());
  await page.goto('/');
  const line = page.getByRole('status');
  await expect(line).toHaveText('Loading…');
  await expect(line).toBeVisible();
  // The ring before the text turns: the style file arrived before the code.
  const motion = () =>
    line.evaluate((part) => getComputedStyle(part, '::before').animationName);
  expect(await motion()).toBe('aia-turn');
  await page.emulateMedia({ reducedMotion: 'reduce' });
  expect(await motion()).toBe('none');
});

// The `test` of `../support/app` fails it on a violation in the console.
test('The policy does not break a screen: every screen opens, with a report in the viewer', async ({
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
    if (screen === 'report') {
      // The viewer has read the file in its worker and has drawn the page.
      await expect(page.locator('.pdfViewer .page[data-page-number="1"]')).toContainText(
        'September traffic',
      );
    }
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

test('a worker may not run a text as code, and the console check sees it', async ({
  page,
  cspViolations,
}) => {
  await page.goto('/');
  await page.evaluate(() => {
    new Worker(URL.createObjectURL(new Blob(['eval("1")'])));
  });
  // Not the refusal of the worker itself: the worker ran, and its `eval` was refused.
  await expect.poll(() => cspViolations.join()).toContain("'unsafe-eval'");
  cspViolations.length = 0; // caused on purpose
});
