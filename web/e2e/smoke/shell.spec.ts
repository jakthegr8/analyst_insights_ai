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

test('A file of the front end is sent compressed: the browser gets the code as gzip', async ({
  page,
}) => {
  const code = page.waitForResponse(/\/main-\w{8}\.js$/);
  const shell = await page.goto('/');
  // The page is asked for at each load. A built file is kept: its name changes with its content.
  expect(shell?.headers()['cache-control']).toBe('no-cache');
  const headers = (await code).headers();
  expect(headers['content-encoding']).toBe('gzip');
  expect(headers['cache-control']).toBe('public, max-age=31536000, immutable');
  expect(headers['content-security-policy']).toContain("script-src 'self'");
  // The code ran: the application took the place of the line that waits.
  await expect(page.locator('aia-root')).not.toContainText('Loading…');
});

test('The loader goes when the data is there: a field under its veil takes a click at once', async ({
  page,
}) => {
  // The list takes longer than the 0.3 seconds that a loader shows at least: the loader goes
  // when the list arrives.
  await page.route(/\/api\/reports\?/, async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 500));
    await route.continue();
  });
  const arrived = page.waitForResponse(/\/api\/reports\?/);
  await page.goto(`/dev/login?as=p01&next=${encodeURIComponent('/#/reports')}`);
  await arrived;
  // The library kept its veil over the window for one second more, and the veil took the click.
  const field = page.getByLabel('Title or file name');
  await field.click({ timeout: 500 });
  await expect(field).toBeFocused();

  // With reduced motion the veil goes in one step. The library has taken its class away after
  // one second: the class is set again here, so that both states of the rule can be read.
  const veil = page.locator('.ngx-overlay');
  await expect(veil).toBeHidden();
  await veil.evaluate((part) => part.classList.add('foreground-closing'));
  await expect(veil).toHaveCSS('transition-duration', '0.15s');
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await expect(veil).toHaveCSS('transition-duration', '0s');
});

test('The code of the other screens is fetched ahead: a first click asks for no code', async ({
  page,
}) => {
  await page.goto(`/dev/login?as=p01&next=${encodeURIComponent('/#/chat')}`);
  await expect(page.locator('[data-screen]')).toHaveAttribute('data-screen', 'chat');
  // The fetch ahead needs no click, and ends by itself.
  await page.waitForLoadState('networkidle');
  const code: string[] = [];
  page.on('request', (request) => {
    if (request.resourceType() === 'script') code.push(request.url());
  });
  await page.getByRole('link', { name: 'Reports', exact: true }).click();
  await expect(page.getByTestId('report-row')).toHaveCount(5);
  expect(code).toEqual([]);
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
  await expect(page.locator('aia-shell')).toBeVisible();
  // With no session, the guard sends every screen to the sign-in screen.
  await expect(page).toHaveTitle('Sign in · Analyst Insights AI');
  await expect(page.locator('[data-screen]')).toHaveAttribute('data-screen', 'sign-in');

  await page.goto(`/dev/login?as=p01&next=${encodeURIComponent('/#/chat')}`);
  await expect(page).toHaveURL(/#\/chat$/);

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
