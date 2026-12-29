import { expect, test as base } from '@playwright/test';

/**
 * The `test` of every end-to-end test: import it from here, not from Playwright.
 *
 * It fails a test when the console of the page, or of one of its workers, shows a violation of
 * the content security policy. A test that causes one on purpose empties `cspViolations` before
 * it ends.
 */
export const test = base.extend<{ cspViolations: string[] }>({
  cspViolations: [
    async ({ page }, use) => {
      const found: string[] = [];
      const keep = (text: string) => {
        if (/content[ -]security[ -]policy/i.test(text)) found.push(text);
      };
      page.on('console', (message) => keep(message.text()));
      // The console of the page leaves out what the browser says about a worker.
      const browserLog = await page.context().newCDPSession(page);
      browserLog.on('Log.entryAdded', ({ entry }) => {
        if (entry.source === 'worker') keep(entry.text);
      });
      await browserLog.send('Log.enable');
      await use(found);
      expect(found, 'The console shows a violation of the content security policy').toEqual([]);
    },
    { auto: true },
  ],
});

export { expect };

/** The hash route of each screen, and the `data-screen` value that its root element has. */
export const SCREENS = [
  ['/sign-in', 'sign-in'],
  ['/chat', 'chat'],
  ['/reports/RPT000124', 'report'], // RPT000123 names a restricted company and does not open
  ['/reports', 'search'],
  ['/coverage', 'coverage'],
  ['/results', 'results'],
  ['/results/RPT000124', 'results-detail'],
] as const;
