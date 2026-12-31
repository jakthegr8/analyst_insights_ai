import { expect, test } from '../support/app';
import { accessibilityFindings } from './accessibility';
import { newAccount, openAs } from './server';

// One after the other: the account tool and the server both write the file of the accounts.
test.describe.configure({ mode: 'serial' });

const CHOSEN = 'a sample text';

test('The real session routes: development sign-in, sign-out and a refused sign-in', async ({
  page,
}) => {
  await openAs(page, 'P01');
  await expect(page.locator('[data-screen]')).toHaveAttribute('data-screen', 'chat');
  await page.getByTestId('sign-out').click();
  await expect(page.getByTestId('sign-in-form')).toBeVisible();
  await expect(page.getByTestId('user-name')).toBeFocused();
  await page.getByTestId('user-name').fill('P01');
  await page.getByTestId('password').fill('not the password');
  await page.getByTestId('sign-in').click();
  await expect(page.getByTestId('message')).toHaveText(
    'The user name or the password is not correct.',
  );
  await page.reload();
  await expect(page.getByTestId('sign-in-form')).toBeVisible();
  await expect(page.getByTestId('user')).toHaveCount(0);
});

test('An empty sign-in on a low laptop window: the form fits, and the field says what is missing', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1180, height: 720 });
  await page.goto('/#/sign-in');
  await expect(page.getByTestId('user-name')).toBeFocused();
  await expect(page.getByTestId('sign-in')).toBeInViewport({ ratio: 1 });
  await page.keyboard.press('Enter');
  await expect(page.getByTestId('user-name-error')).toHaveText('Enter your user name.');
  await expect(page.getByTestId('password-error')).toHaveText('Enter your password.');
  await expect(page.getByTestId('user-name')).toBeFocused();
  await expect(page.getByTestId('sign-in')).toBeInViewport({ ratio: 1 });
});

test('A button waits: the sign-in button shows the ring until the reply arrives', async ({
  page,
}) => {
  let reply!: () => void;
  const held = new Promise<void>((resolve) => (reply = resolve));
  await page.route('**/api/session', async (route) => {
    if (route.request().method() === 'POST') await held;
    await route.continue();
  });
  await page.goto('/#/sign-in');
  // A name that no account has: the refused try counts against no account.
  await page.getByTestId('user-name').fill('nobody');
  await page.getByTestId('password').fill('not the password');
  const button = page.getByTestId('sign-in');
  await button.click();
  await expect(button).toHaveAttribute('aria-busy', 'true');
  await expect(button).toHaveText('Signing in…');
  expect(await button.evaluate((part) => getComputedStyle(part, '::before').animationName)).toBe(
    'aia-turn',
  );

  reply();
  await expect(page.getByTestId('message')).toHaveText(
    'The user name or the password is not correct.',
  );
  await expect(button).toHaveAttribute('aria-busy', 'false');
  await expect(button).toHaveText('Sign in');
});

test('A deep link and a temporary password: sign-in, the change form, then the wanted screen', async ({
  page,
}) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  const account = newAccount();
  await page.goto('/#/reports/RPT000124');
  await expect(page).toHaveURL(/#\/sign-in/);
  await expect(page.getByTestId('capability')).toHaveCount(6);
  await expect(page.getByTestId('navigation')).toHaveCount(0);
  await page.getByTestId('user-name').fill(account.name);
  await page.getByTestId('password').fill(account.password);
  await page.getByTestId('sign-in').click();

  await expect(page.getByTestId('change-password')).toBeDisabled();
  expect(await accessibilityFindings(page)).toEqual([]);
  await page.getByTestId('current-password').fill(account.password);
  await page.getByTestId('new-password').fill(CHOSEN);
  await page.getByTestId('repeated-password').fill(CHOSEN);
  await page.getByTestId('change-password').click();
  await expect(page).toHaveURL(/#\/reports\/RPT000124$/);
  await expect(page.locator('[data-screen]')).toHaveAttribute('data-screen', 'report');
  await expect(page.getByTestId('user')).toContainText('Sell side');
});

test('Keyboard only: sign in, ask, open a source and open the report', async ({ page }) => {
  const account = newAccount();
  await page.goto('/#/chat');
  await expect(page.getByTestId('sign-in-form')).toBeVisible();

  /**
   * Presses Tab until the part has the focus, and checks that the focus is visible.
   * `ring`: the element that shows the ring, when it is not the part itself.
   */
  const reach = async (id: string, part = page.getByTestId(id).first(), ring = part) => {
    await expect(part).toBeVisible();
    for (let presses = 0; presses < 60; presses += 1) {
      if (await part.evaluate((element) => element === document.activeElement)) break;
      await page.keyboard.press('Tab');
    }
    await expect(part).toBeFocused();
    expect(await ring.evaluate((element) => getComputedStyle(element).outlineStyle)).toBe('solid');
  };

  await reach('user-name');
  await page.keyboard.type(account.name);
  await reach('password');
  await page.keyboard.type(account.password);
  await page.keyboard.press('Enter');
  await reach('current-password');
  await page.keyboard.type(account.password);
  await reach('new-password');
  await page.keyboard.type(CHOSEN);
  await reach('repeated-password');
  await page.keyboard.type(CHOSEN);
  await page.keyboard.press('Enter');

  // The ring of the question is the ring of its box.
  await reach('question', page.getByTestId('question'), page.locator('aia-ask-box form'));
  await page.keyboard.type('What is our target on ZZRL');
  await expect(page.getByTestId('companies')).toContainText('Sample Rail Co.');
  await page.keyboard.press('ArrowDown');
  await page.keyboard.press('Enter');
  await expect(page.getByTestId('question')).toHaveValue(
    'What is our target on Sample Rail Co. (ZZRL) ',
  );
  await page.keyboard.press('Enter');
  await expect(page.getByTestId('saved')).toBeVisible();
  await reach('citation');
  await page.keyboard.press('Enter');
  await expect(page.getByTestId('source').first()).toBeFocused();
  const opens = page.getByTestId('source-report').filter({ hasText: 'Target raised' }).first();
  await reach('open-report', opens.getByTestId('open-report').first());
  await page.keyboard.press('Enter');
  await expect(page).toHaveURL(/#\/reports\/RPT000124\?page=\d+$/);
  await expect(page.getByTestId('report-title')).toContainText('Target raised');
  const main = page.locator('main');
  await expect(main).toBeFocused();
  expect(await main.evaluate((element) => getComputedStyle(element).outlineStyle)).toBe('solid');
});
