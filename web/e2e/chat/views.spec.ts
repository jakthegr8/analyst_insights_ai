import { ask } from '../ask/server';
import { CLASSIC_VIEW } from '../../src/app/core/classic-view';
import { expect, test } from '../support/app';
import { conversationLink, openChat } from './chat';

// The switch between the two views (docs/specs/09-web-ui.md, "The user chooses between two
// views"). The server takes 10 questions a minute for each user: p02 has 1 here.

/** A test of the choice between the two views. It waits while the classic view is switched off. */
const withClassic = CLASSIC_VIEW ? test : test.skip;

/** The header of every screen but the chat screen. */
const header = 'aia-shell > header';

test('The side bar is only on the chat screen, no switch shows, and an old address opens the chat', async ({
  page,
}) => {
  test.skip(CLASSIC_VIEW, 'The classic view is on.');
  // The browser of this user keeps the choice of an earlier visit.
  await page.addInitScript(() => localStorage.setItem('aia.view', 'classic'));
  await openChat(page, 'p02');
  const question = 'What drives grain carloads at ZZRL?';
  await ask(page, question);
  const address = page.url();
  for (const [route, side] of [
    ['/reports', 0],
    ['/coverage', 0],
    ['/', 1],
  ] as const) {
    await page.goto(`/#${route}`);
    await expect(page.getByTestId('side-bar')).toHaveCount(side);
    await expect(page.locator(header)).toHaveCount(1 - side);
    await expect(page.getByTestId('view-switch')).toHaveCount(0);
  }
  await page.goto(address.replace('#/chat', '#/ask'));
  await expect(page).toHaveURL(address);
  await expect(page.locator('[data-screen]')).toHaveAttribute('data-screen', 'chat');
  await expect(page.getByTestId('asked')).toHaveText([question]);
});

withClassic('The switch keeps the conversation: both ask screens show the same thread', async ({
  page,
}) => {
  const question = 'What is our target on ZZRL and what drives it?';
  await openChat(page, 'p02', '/ask');
  await ask(page, question);
  const conversation = /conversation=([0-9a-f-]{36})$/.exec(page.url())?.[1];
  expect(conversation).toBeTruthy();
  const classic = page.getByTestId('view-switch').getByRole('button', { name: 'Classic' });
  await expect(classic).toHaveAttribute('aria-pressed', 'true');

  await page.getByTestId('view-switch').getByRole('button', { name: 'Chat' }).click();
  await expect(page).toHaveURL(new RegExp(`#/chat\\?conversation=${conversation}$`));
  await expect(page.locator('[data-screen]')).toHaveAttribute('data-screen', 'chat');
  await expect(page.locator(header)).toHaveCount(0);
  await expect(page.getByTestId('asked')).toHaveText([question]);
  await expect(page.locator('.turn').getByTestId('saved')).toBeVisible();
  await expect(conversationLink(page, page.url())).toContainText(question);
  await expect(conversationLink(page, page.url())).toHaveAttribute('aria-current', 'true');

  await test.step('The browser keeps the view', async () => {
    await page.goto('/');
    await expect(page).toHaveURL(/#\/chat$/);
    await page.reload();
    await expect(page.getByTestId('side-bar')).toBeVisible();
    await expect(page.locator(header)).toHaveCount(0);
    await conversationLink(page, `conversation=${conversation}`).click();
    await expect(page.getByTestId('asked')).toHaveText([question]);
  });

  await page.getByTestId('view-switch').getByRole('button', { name: 'Classic' }).click();
  await expect(page).toHaveURL(new RegExp(`#/ask\\?conversation=${conversation}$`));
  await expect(page.locator('[data-screen]')).toHaveAttribute('data-screen', 'ask');
  await expect(page.locator(header)).toBeVisible();
  await expect(page.getByTestId('side-bar')).toHaveCount(0);
  await expect(page.getByTestId('asked')).toHaveText([question]);
  await page.goto('/');
  await expect(page).toHaveURL(/#\/ask$/);
});

withClassic('The switch on another screen: the screen stays, in the frame of the other view', async ({
  page,
}) => {
  await openChat(page, 'p01', '/reports');
  await expect(page.getByTestId('report-row').first()).toBeVisible();
  const rows = await page.getByTestId('report-row').count();
  await page.getByTestId('view-switch').getByRole('button', { name: 'Chat' }).click();

  await test.step('A screen in the chat frame', async () => {
    await expect(page.getByTestId('side-bar')).toBeVisible();
    await expect(page).toHaveURL(/#\/reports$/);
    await expect(
      page.getByTestId('view-switch').getByRole('button', { name: 'Chat' }),
    ).toBeFocused();
    await expect(page.locator(header)).toHaveCount(0);
    await expect(page.locator('aia-shell > footer')).toHaveCount(0);
    await expect(page.locator('[data-screen]')).toHaveAttribute('data-screen', 'search');
    await expect(page.getByTestId('report-row')).toHaveCount(rows);
    const screens = page.getByTestId('navigation');
    await expect(screens.getByRole('link', { name: 'Reports' })).toHaveAttribute(
      'aria-current',
      'page',
    );
    await page.getByTestId('report-row').first().getByRole('link').click();
    await expect(page.locator('[data-screen]')).toHaveAttribute('data-screen', 'report');
    await expect(page.getByTestId('side-bar')).toBeVisible();
    await expect(page.locator(header)).toHaveCount(0);
    await screens.getByRole('link', { name: 'Coverage and ratings' }).click();
    await expect(page.locator('[data-screen]')).toHaveAttribute('data-screen', 'coverage');
    await expect(page.getByTestId('coverage-row').first()).toBeVisible();
    await expect(page.getByTestId('side-bar')).toBeVisible();
  });

  await page.getByTestId('view-switch').getByRole('button', { name: 'Classic' }).click();
  await expect(page.locator(header)).toBeVisible();
  await expect(page.getByTestId('side-bar')).toHaveCount(0);
  await expect(page).toHaveURL(/#\/coverage$/);
  await expect(page.getByTestId('coverage-row').first()).toBeVisible();
  await expect(
    page.getByTestId('view-switch').getByRole('button', { name: 'Classic' }),
  ).toBeFocused();
});

withClassic('The address sets the view: #/chat opens the chat view, and #/ask the classic view', async ({
  page,
}) => {
  await openChat(page, 'p01', '/ask');
  await expect(page.locator(header)).toBeVisible();
  await page.goto('/#/chat');
  await expect(page.getByTestId('side-bar')).toBeVisible();
  await expect(page.locator(header)).toHaveCount(0);
  await page.goto('/#/coverage');
  await expect(page.getByTestId('side-bar')).toBeVisible();
  await page.reload();
  await expect(page.getByTestId('side-bar')).toBeVisible();
  await page.goto('/#/ask');
  await expect(page.locator(header)).toBeVisible();
  await expect(page.getByTestId('side-bar')).toHaveCount(0);

  // The sign-in screen has the header in both views.
  await page.goto('/#/chat');
  await page.getByTestId('sign-out').click();
  await expect(page.getByTestId('sign-in-form')).toBeVisible();
  await expect(page.locator(header)).toBeVisible();
  await expect(page.getByTestId('side-bar')).toHaveCount(0);
});
