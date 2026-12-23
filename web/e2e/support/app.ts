import { expect, test as base } from '@playwright/test';

/**
 * The `test` of every end-to-end test: import it from here, not from Playwright.
 *
 * It fails a test when the console of the page shows a violation of the content security
 * policy. A test that causes one on purpose empties `cspViolations` before it ends.
 */
export const test = base.extend<{ cspViolations: string[] }>({
  cspViolations: [
    async ({ page }, use) => {
      const found: string[] = [];
      page.on('console', (message) => {
        if (/content[ -]security[ -]policy/i.test(message.text())) {
          found.push(message.text());
        }
      });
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
  ['/ask', 'ask'],
  ['/reports/RPT000124', 'report'], // RPT000123 names a restricted company and does not open
  ['/reports', 'search'],
  ['/coverage', 'coverage'],
] as const;
