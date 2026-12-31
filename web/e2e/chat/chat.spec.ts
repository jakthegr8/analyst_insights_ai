import { accessibilityFindings } from '../ask/accessibility';
import { expect, test } from '../support/app';
import { askInChat, conversationLink, motion, openChat, watchSideScroll } from './chat';

// The chat view (docs/specs/09-web-ui.md, "The two views"). The server takes 10 questions a
// minute for each user: p01 has 5 here, p02 has 3, and p04 has 3. `views.spec.ts` has 1 as p02.

const ANSWERED = 'What drives grain carloads at ZZRL?';
const DECLINED = 'What is our view on ZZBK?';

/** The turns that the page asks for. */
function sentTurns(page: import('@playwright/test').Page): Record<string, unknown>[] {
  const sent: Record<string, unknown>[] = [];
  page.on('request', (request) => {
    if (request.method() === 'POST' && request.url().endsWith('/api/turns')) {
      sent.push(request.postDataJSON() as Record<string, unknown>);
    }
  });
  return sent;
}

test('A thread in the chat view: the answer, its sources, its checks and the panel', async ({
  page,
}) => {
  const sent = sentTurns(page);
  // The user turned the suggestions on at an earlier visit: the browser kept the choice.
  await page.addInitScript(() => {
    if (localStorage.getItem('aia.suggestions') === null) {
      localStorage.setItem('aia.suggestions', 'on');
    }
  });
  await openChat(page, 'p01');
  await expect(page.getByTestId('empty')).toContainText('Ask the research');
  await expect(page.getByTestId('thread')).toHaveCount(0);
  await expect(page.getByTestId('panel')).toBeHidden();

  const turn = await askInChat(page, ANSWERED);
  expect(sent).toEqual([expect.objectContaining({ origin: 'ask', conversation_id: null })]);
  await expect(page).toHaveURL(/#\/chat\?conversation=[0-9a-f-]{36}$/);
  await expect(page.getByTestId('title')).toHaveText(ANSWERED);
  await expect(turn.getByTestId('block').first()).toBeVisible();
  await expect(turn.getByTestId('suggestions')).toBeVisible();
  await expect(conversationLink(page, page.url())).toContainText(ANSWERED);
  await expect(conversationLink(page, page.url())).toHaveAttribute('aria-current', 'true');
  // The panel shows the turn that the user asked last.
  const panel = page.getByTestId('panel');
  // One turn: the panel can be for no other, so no line names it.
  await expect(panel.getByTestId('panel-for')).toHaveCount(0);
  await expect(panel.getByTestId('source').first()).toBeVisible();
  await expect(panel.getByTestId('checks')).toContainText('Enough evidence');
  // The sources of one report stand in one box, and one line gives the result of the checks.
  await expect(panel.getByTestId('source-report').first().locator('.title')).toBeVisible();
  await expect(panel.getByTestId('checks-summary')).toContainText('sentences passed');
  await expect(turn.getByTestId('view-line')).toContainText('firm view');
  await expect(page).toHaveTitle(`${ANSWERED} · Analyst Insights AI`);
  await expect(page.getByTestId('question')).toBeFocused();
  await expect(turn.getByTestId('turn-panel')).toHaveText('Sources and checks');
  await expect(turn.getByTestId('turn-panel')).toHaveAttribute('aria-expanded', 'true');

  await test.step('The panel closes and opens', async () => {
    const toggle = page.getByTestId('panel-toggle');
    await expect(toggle).toHaveAccessibleName('Hide the sources and checks');
    await expect(toggle).toHaveAttribute('aria-expanded', 'true');
    await expect(toggle).toHaveAttribute('aria-controls', 'aia-panel');
    await toggle.click();
    await expect(panel).toBeHidden();
    await expect(toggle).toHaveAccessibleName('Show the sources and checks');
    await expect(toggle).toHaveAttribute('aria-expanded', 'false');
    await expect(toggle).toBeFocused();
    await expect(turn.getByTestId('turn-panel')).toHaveAttribute('aria-expanded', 'false');
    await page.reload();
    await expect(page.locator('.turn').getByTestId('saved')).toBeVisible();
    await expect(panel).toBeHidden();
    await expect(toggle).toHaveAttribute('aria-expanded', 'false');
  });

  await test.step('A citation in the chat view', async () => {
    const moved = await watchSideScroll(page);
    await page.locator('.turn').getByTestId('citation').first().click();
    await expect(panel).toBeVisible();
    const source = panel.locator('.source.active');
    await expect(source).toHaveAttribute('aria-current', 'true');
    await expect(source).toBeFocused();
    await expect(page.locator('#aia-panel')).toBeInViewport({ ratio: 1 });
    expect(await moved(), 'the thread does not scroll to the side').toBe(0);
    // The first source is a report that this user cannot open.
    await panel.getByTestId('open-report').first().click();
    await expect(page).toHaveURL(/#\/reports\/RPT\d+\?page=\d+$/);
    // The report opens under the header, and Back shows the thread again.
    await expect(page.getByTestId('side-bar')).toHaveCount(0);
    await expect(page.getByTestId('crumb')).toBeVisible();
    await page.goBack();
    await expect(page.getByTestId('asked')).toHaveText([ANSWERED]);
    // Back from a report: the source that the user left shows as chosen, with its sentences.
    await expect(panel.locator('.source.active')).toHaveCount(1);
    await expect(page.locator('.turn .block.cited').first()).toBeVisible();
    // Escape on the source leads back to its number in the thread.
    await panel.locator('.source.active').focus();
    await page.keyboard.press('Escape');
    await expect(page.locator('.turn .citation.on').first()).toBeFocused();
  });

  await test.step('A number in the source list scrolls to its sentence', async () => {
    const name = await panel.locator('.source.active').getByTestId('source-no').textContent();
    const number = panel.getByTestId('source-no').filter({ hasText: name!.trim() });
    const sentence = page.locator('.turn .block.cited').first();
    const size = page.viewportSize()!;
    await number.click(); // takes the choice of the step before away
    await expect(sentence).toHaveCount(0);
    await page.setViewportSize({ width: size.width, height: 420 });
    await page.getByTestId('suggestions').evaluate((end) => end.scrollIntoView({ block: 'end' }));
    await expect(page.locator('.turn .citation').first()).not.toBeInViewport();
    await number.click();
    await expect(sentence).toBeInViewport({ ratio: 1 });
    await page.setViewportSize(size);
  });

  await test.step('The user turns the suggestions off', async () => {
    const part = page.getByTestId('suggestions');
    const control = part.getByTestId('suggestions-switch');
    await expect(part.locator('.chips button')).toHaveCount(3);
    await expect(control).toBeChecked();
    await control.click();
    await expect(part.locator('.chips button')).toHaveCount(0);
    await expect(control).toBeFocused();
    expect(await page.evaluate(() => localStorage.getItem('aia.suggestions'))).toBe('off');
  });
});

test('A first visit has the suggestions off: the request says so, and the switch turns them on', async ({
  page,
}) => {
  const sent = sentTurns(page);
  // The browser keeps no choice: the start value is off.
  await openChat(page, 'p01');
  expect(await page.evaluate(() => localStorage.getItem('aia.suggestions'))).toBeNull();
  const turn = await askInChat(page, ANSWERED);
  expect(sent).toEqual([expect.objectContaining({ suggestions: false })]);
  const part = turn.getByTestId('suggestions');
  const control = part.getByTestId('suggestions-switch');
  await expect(control).toHaveAccessibleName('Suggestions');
  await expect(control).not.toBeChecked();
  await expect(part.locator('.chips button')).toHaveCount(0);

  // The answer was asked without suggestions: the server makes some now, and they stay when the
  // note on speed dissolves after 6 seconds.
  await control.click();
  await expect(control).toBeChecked();
  await expect(control).toBeFocused();
  const note = part.getByTestId('suggestions-note');
  await expect(note).toHaveText(
    'Suggestions are on. An answer can take a little longer to finish.',
  );
  await expect(note).toHaveRole('status');
  expect(await page.evaluate(() => localStorage.getItem('aia.suggestions'))).toBe('on');
  await expect(part.locator('.chips button').first()).toBeVisible();
  await expect(note).toHaveCount(0, { timeout: 10_000 });
  await expect(part.locator('.chips button').first()).toBeVisible();
  await expect(control).toBeFocused();
});

test('A decline in the chat view: the text, and the checks in the panel', async ({ page }) => {
  await openChat(page, 'p01');
  const turn = await askInChat(page, DECLINED);
  await expect(turn.getByTestId('decline')).toContainText('Restricted: ZZBK');
  await expect(turn.getByTestId('block')).toHaveCount(0);
  await expect(turn.getByTestId('copy')).toHaveCount(0);
  const control = turn.getByTestId('turn-panel');
  await expect(control).toHaveText('Checks on this turn');
  await expect(control).toHaveAttribute('aria-expanded', 'true');
  const panel = page.getByTestId('panel');
  await expect(panel.getByTestId('no-sources')).toHaveText('No report was read for this question.');
  await expect(panel.getByTestId('source')).toHaveCount(0);
  await expect(panel.getByTestId('checks')).toContainText('Restricted list');
  // The control closes the panel, and opens it again.
  await control.click();
  await expect(panel).toBeHidden();
  await expect(control).toHaveAttribute('aria-expanded', 'false');
  await control.click();
  await expect(panel.getByTestId('checks')).toBeVisible();
});

test('An earlier conversation in the chat view: the side bar opens it, and no model runs', async ({
  page,
}) => {
  const first = 'What are the risks on ZZRL?';
  const second = 'What is the target of ZZRL after the September data?';
  const sent = sentTurns(page);
  await openChat(page, 'p02');
  await askInChat(page, first);
  const earlier = page.url();

  await test.step('A new conversation in the chat view', async () => {
    await page.getByTestId('new-conversation').click();
    await expect(page).toHaveURL(/#\/chat$/);
    await expect(page.getByTestId('empty')).toBeVisible();
    await expect(page.getByTestId('asked')).toHaveCount(0);
    await expect(page.getByTestId('question')).toBeFocused();
    await askInChat(page, second);
    expect(sent.map((turn) => turn['conversation_id'])).toEqual([null, null]);
    expect(page.url()).not.toBe(earlier);
    await expect(page.getByTestId('asked')).toHaveText([second]);
  });

  const latest = page.url();
  const list = page.getByTestId('conversations');
  await expect(list.getByRole('link')).toHaveCount(await list.getByRole('listitem').count());
  await expect(conversationLink(page, earlier)).toContainText(first);
  await expect(conversationLink(page, latest)).toContainText(second);
  await conversationLink(page, earlier).click();
  await expect(page).toHaveURL(earlier);
  await expect(page.getByTestId('asked')).toHaveText([first]);
  await expect(page.locator('.turn').getByTestId('saved')).toBeVisible();
  await expect(page.getByTestId('panel').getByTestId('source').first()).toBeVisible();
  await expect(conversationLink(page, earlier)).toHaveAttribute('aria-current', 'true');
  await expect(conversationLink(page, latest)).not.toHaveAttribute('aria-current');
  expect(sent.length, 'opening a conversation asks nothing').toBe(2);

  // The open conversation is deleted: it closes, the other one stays, and a reload keeps it so.
  const line = conversationLink(page, earlier).locator('..');
  await line.getByTestId('delete').click();
  await expect(line.getByTestId('delete-no')).toBeFocused();
  expect(await accessibilityFindings(page)).toEqual([]);
  await line.getByTestId('delete-yes').click();
  await expect(conversationLink(page, earlier)).toHaveCount(0);
  await expect(page).toHaveURL(/#\/chat$/);
  await expect(page.getByTestId('empty')).toBeVisible();
  await page.reload();
  await expect(conversationLink(page, latest)).toBeVisible();
  await expect(conversationLink(page, earlier)).toHaveCount(0);
  await page.goto(earlier);
  await expect(page.getByTestId('message')).toHaveText('This conversation is not available.');
});

test('The side bar closes to a rail: icons with names, and the browser keeps the state', async ({
  page,
}) => {
  await openChat(page, 'p01');
  const side = page.getByTestId('side-bar');
  const toggle = page.getByTestId('side-toggle');
  await expect(toggle).toHaveAccessibleName('Hide the side bar');
  await expect(toggle).toHaveAttribute('aria-expanded', 'true');
  await expect(toggle).toHaveAttribute('aria-controls', 'aia-side');
  // The credit line is a tab at the edge of the window, not a line of the side bar.
  await expect(side.getByTestId('credit')).toHaveCount(0);
  await expect(page.getByTestId('credit')).toHaveText(/^POC by \S+( \S+)*$/);
  const open = (await side.boundingBox())!.width;

  await toggle.click();
  await expect(toggle).toHaveAccessibleName('Show the side bar');
  await expect(toggle).toHaveAttribute('aria-expanded', 'false');
  await expect(toggle).toBeFocused();
  expect((await side.boundingBox())!.width).toBeLessThan(open / 3);
  await expect(page.getByTestId('user')).toHaveCount(0);
  for (const name of ['New conversation', 'Ask', 'Reports', 'Coverage and ratings']) {
    await expect(side.getByRole('link', { name, exact: true })).toBeVisible();
  }

  await page.reload();
  await expect(toggle).toHaveAttribute('aria-expanded', 'false');
  // The account of the rail is a menu.
  const account = page.getByTestId('account');
  await expect(account).toHaveAccessibleName(/^Account: .+, Analyst/);
  await account.click();
  await expect(page.getByRole('menuitem', { name: 'Sign out' })).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(page.getByRole('menuitem')).toHaveCount(0);

  await toggle.click();
  await expect(toggle).toHaveAttribute('aria-expanded', 'true');
  await expect(page.getByTestId('user')).toBeVisible();
});

test('The chat view on a narrow window: the side bar and the panel open over the thread', async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await openChat(page, 'p02');
  const side = page.getByTestId('side-bar');
  const menu = page.getByTestId('menu-toggle');
  // A side is fully in view before the test closes it again. The library loses the end of a
  // slide when it opens and closes in one frame, and no person is that fast.
  const slidIn = (id: string) => expect(page.locator(id)).toBeInViewport({ ratio: 1 });
  await expect(side).toBeHidden();
  await expect(menu).toHaveAttribute('aria-expanded', 'false');
  await expect(menu).toHaveAttribute('aria-controls', 'aia-side');

  await menu.click();
  await expect(side).toBeVisible();
  await expect(menu).toHaveAttribute('aria-expanded', 'true');
  await expect(side.getByTestId('user')).toBeVisible();
  await slidIn('#aia-side');
  await page.keyboard.press('Escape');
  await expect(side).toBeHidden();
  await expect(menu).toBeFocused();

  // A click beside the side bar closes it, and so does a link of the side bar.
  await menu.click();
  await slidIn('#aia-side');
  const beside = page.locator('aia-chat-frame > mat-sidenav-container > .mat-drawer-backdrop');
  // Above the view switch, which floats at the middle of the right edge.
  await beside.click({ position: { x: 370, y: 200 } });
  await expect(side).toBeHidden();
  await menu.click();
  await side.getByRole('link', { name: 'Reports' }).click();
  await expect(page.locator('[data-screen]')).toHaveAttribute('data-screen', 'search');
  await expect(side).toHaveCount(0);
  await page.getByRole('link', { name: 'Ask', exact: true }).click();
  await expect(menu).toHaveAttribute('aria-expanded', 'false');
  await expect(page.getByTestId('empty')).toBeVisible();

  const turn = await askInChat(page, ANSWERED);
  const panel = page.getByTestId('panel');
  await expect(panel).toBeHidden();
  const moved = await watchSideScroll(page);
  await turn.getByTestId('turn-panel').click();
  await expect(panel.getByTestId('source').first()).toBeVisible();
  await expect(page.getByTestId('panel-toggle')).toBeFocused();
  await slidIn('#aia-panel');
  expect(await moved(), 'the thread does not scroll to the side').toBe(0);
  await page.keyboard.press('Escape');
  await expect(panel).toBeHidden();
  await expect(turn.getByTestId('turn-panel')).toBeFocused();
  // Nothing is wider than the window.
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});

test('The chat view on a window of middle width: the panel stands beside the thread', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1100, height: 800 });
  await openChat(page, 'p04');
  const frame = page.locator('aia-chat-frame > mat-sidenav-container');
  const panel = page.locator('#aia-panel');
  // The empty screen has no panel, and keeps its side bar.
  await expect(frame).not.toHaveClass(/rail/);
  await askInChat(page, ANSWERED);
  // The panel is beside the thread and not over it, and the side bar is a rail.
  await expect(panel).toHaveClass(/mat-drawer-side/);
  await expect(panel).toBeInViewport({ ratio: 1 });
  await expect(frame).toHaveClass(/rail/);
  const thread = await page.getByTestId('thread').boundingBox();
  const beside = await panel.boundingBox();
  expect(thread!.x + thread!.width).toBeLessThanOrEqual(beside!.x + 1);
  // "Show the side bar": the two do not fit beside the thread, so the panel closes.
  await page.getByTestId('side-toggle').click();
  await expect(frame).not.toHaveClass(/rail/);
  await expect(page.getByTestId('panel')).toBeHidden();
  // The rail comes back with the panel, and has a way to the conversations.
  await page.getByTestId('turn-panel').click();
  await expect(frame).toHaveClass(/rail/);
  await page.getByTestId('conversations-toggle').click();
  await expect(page.locator('#aia-side-conversations')).toBeFocused();

  await test.step('A thread in the chat view: the newest question stands at the upper end', async () => {
    await page.setViewportSize({ width: 1440, height: 900 });
    const second = await askInChat(page, 'Which risks do the reports list for Sample Rail Co.?');
    const offset = () =>
      second.evaluate((turn) => {
        const thread = turn.closest('[data-testid="thread"]')!;
        return Math.round(turn.getBoundingClientRect().top - thread.getBoundingClientRect().top);
      });
    // 28 pixels of room above the turn, give or take the rounding of a part of a pixel.
    const atTheTop = async () => Math.abs((await offset()) - 28) <= 2;
    // The view followed the answer. When the conversation opens again, it shows from its question.
    await page.reload();
    await expect(second.getByTestId('saved')).toBeVisible();
    await expect.poll(atTheTop).toBe(true);
  });
});

test('The control Skip: the first stop of the Tab key leads to the question box', async ({ page }) => {
  await openChat(page, 'p02');
  const skip = page.getByTestId('skip');
  await expect(page.getByTestId('question')).toBeFocused();
  // The stop before the first control of the side bar.
  await page.getByTestId('side-toggle').focus();
  await page.keyboard.press('Shift+Tab');
  await expect(skip).toBeFocused();
  await expect(skip).toHaveText('Skip to the question box');
  await expect(skip).toBeInViewport({ ratio: 1 });
  await page.keyboard.press('Enter');
  await expect(page.getByTestId('question')).toBeFocused();
  await expect(skip).not.toBeInViewport();
});

test('Keyboard only in the chat view: ask, open a source, close both sides, open a screen', async ({
  page,
}) => {
  await openChat(page, 'p01');

  /**
   * Presses Tab until the part has the focus, and checks that the focus is visible.
   * `ring`: the element that shows the ring, when it is not the part itself.
   */
  const reach = async (part: import('@playwright/test').Locator, ring = part) => {
    await expect(part).toBeVisible();
    for (let presses = 0; presses < 80; presses += 1) {
      if (await part.evaluate((element) => element === document.activeElement)) break;
      await page.keyboard.press('Tab');
    }
    await expect(part).toBeFocused();
    expect(await ring.evaluate((element) => getComputedStyle(element).outlineStyle)).toBe('solid');
  };
  const onBody = () => page.evaluate(() => document.activeElement === document.body);

  // The ring of the question is the ring of its box.
  await reach(page.getByTestId('question'), page.locator('aia-ask-box form'));
  await page.keyboard.type(ANSWERED);
  await page.keyboard.press('Enter');
  const turn = page.locator('.turn').last();
  await expect(turn.getByTestId('saved')).toBeVisible();

  await reach(turn.getByTestId('citation').first());
  await page.keyboard.press('Enter');
  await expect(page.getByTestId('panel').locator('.source.active')).toBeFocused();

  const panel = page.getByTestId('panel-toggle');
  await reach(panel);
  await page.keyboard.press('Enter');
  await expect(page.getByTestId('panel')).toBeHidden();
  await expect(panel).toHaveAttribute('aria-expanded', 'false');
  // The focus is back on the control that opened the panel.
  await expect(turn.getByTestId('citation').first()).toBeFocused();
  await reach(panel);
  await page.keyboard.press('Enter');
  await expect(page.getByTestId('panel')).toBeVisible();
  await expect(panel).toBeFocused();
  // The panel is fully in view before it closes again: see the narrow window.
  await expect(page.locator('#aia-panel')).toBeInViewport({ ratio: 1 });
  await page.keyboard.press('Enter');
  await expect(page.getByTestId('panel')).toBeHidden();
  await expect(panel).toBeFocused();
  await expect(panel).toHaveAttribute('aria-expanded', 'false');
  expect(await onBody()).toBe(false);

  const side = page.getByTestId('side-toggle');
  await reach(side);
  await page.keyboard.press('Enter');
  await expect(side).toHaveAttribute('aria-expanded', 'false');
  await expect(side).toBeFocused();

  await reach(page.getByTestId('navigation').getByRole('link', { name: 'Reports' }));
  await page.keyboard.press('Enter');
  await expect(page.locator('[data-screen]')).toHaveAttribute('data-screen', 'search');
  const main = page.locator('main');
  await expect(main).toBeFocused();
  expect(await main.evaluate((element) => getComputedStyle(element).outlineStyle)).toBe('solid');
});

test('The automated check of the chat view: no accessibility finding, open and closed', async ({
  page,
}) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await openChat(page, 'p01');
  await expect(page.getByTestId('starters')).toBeVisible();
  expect(await accessibilityFindings(page), 'the empty screen').toEqual([]);

  const turn = await askInChat(page, 'What is our target on ZZRL and what drives it?');
  await turn.getByTestId('citation').first().click();
  await turn.getByTestId('thumbs-down').click();
  await expect(turn.getByTestId('feedback-form')).toBeVisible();
  expect(await accessibilityFindings(page), 'an answer with the panel').toEqual([]);

  await page.getByTestId('panel-toggle').click();
  await page.getByTestId('side-toggle').click();
  await expect(page.getByTestId('panel')).toBeHidden();
  expect(await accessibilityFindings(page), 'both sides closed').toEqual([]);
  await page.getByTestId('account').click();
  await expect(page.getByRole('menuitem', { name: 'Sign out' })).toBeVisible();
  expect(await accessibilityFindings(page), 'the account menu').toEqual([]);
  await page.keyboard.press('Escape');

  await page.getByTestId('side-toggle').click();
  await page.getByTestId('navigation').getByRole('link', { name: 'Reports' }).click();
  await expect(page.getByTestId('report-row').first()).toBeVisible();
  expect(await accessibilityFindings(page), 'a screen with the header').toEqual([]);

  await page.goto('/#/chat');
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByTestId('menu-toggle').click();
  await expect(page.getByTestId('side-bar')).toBeVisible();
  expect(await accessibilityFindings(page), 'the side bar over a narrow screen').toEqual([]);
});

test('The mark turns while a request runs: beside the answer and in the side bar', async ({
  page,
}) => {
  await openChat(page, 'p04');
  const logo = page.getByTestId('side-bar').locator('.logo');
  // The mark wakes once when the application opens, and then rests.
  await expect.poll(() => motion(logo), { timeout: 10_000 }).toBe('none');

  // The stream of the turn waits until the test lets it go: the turn runs meanwhile.
  let release!: () => void;
  const held = new Promise<void>((resolve) => (release = resolve));
  await page.route(/\/api\/turns\/[^/]+\/events/, async (route) => {
    await held;
    await route.continue();
  });
  await page.getByTestId('question').fill(ANSWERED);
  await page.getByTestId('question').press('Enter');
  const turn = page.locator('.turn').last();
  const mark = turn.locator('.avatar svg');
  await expect(turn.getByTestId('status')).toBeVisible();
  expect(await motion(mark)).toContain('mark-work');
  expect(await motion(logo)).toContain('mark-work');

  await test.step('Reduced motion in the chat view', async () => {
    await page.emulateMedia({ reducedMotion: 'reduce' });
    expect(await motion(mark)).toBe('none');
    expect(await motion(logo)).toBe('none');
    await page.emulateMedia({ reducedMotion: 'no-preference' });
  });

  release();
  await expect(turn.getByTestId('saved')).toBeVisible();
  expect(await motion(mark)).toBe('none');
  expect(await motion(logo)).toBe('none');
});

test('The Motion switch: stops the blink of the large mark, and the browser keeps the choice', async ({
  page,
}) => {
  await openChat(page, 'p04');
  const mark = page.getByTestId('empty').locator('svg.large');
  const toggle = page.getByRole('switch', { name: 'Motion' });
  await expect(toggle).toBeChecked();
  expect(await motion(mark)).toContain('mark-blink');
  await toggle.click();
  await expect(toggle).not.toBeChecked();
  expect(await motion(mark)).toBe('none');
  await page.reload();
  await expect(toggle).not.toBeChecked();
  expect(await motion(mark)).toBe('none');

  await test.step('Reduced motion in the chat view', async () => {
    await toggle.click();
    expect(await motion(mark)).toContain('mark-blink');
    await page.emulateMedia({ reducedMotion: 'reduce' });
    expect(await motion(mark)).toBe('none');
    await expect(toggle).toBeHidden();
  });
});

test('The brief on the empty ask screen: the chat view shows it under the starter questions', async ({
  page,
}) => {
  await openChat(page, 'p01'); // the companies of Analyst A are the "my names" of p01
  const panel = page.getByRole('region', { name: 'Latest on my names' });
  await expect(panel).toBeVisible();
  const reply = await page.request.get('/api/brief');
  const { items } = (await reply.json()) as { items: { text: string }[] };
  expect(items.length).toBeGreaterThan(1);
  await expect(page.getByTestId('brief-item').locator('p')).toHaveText(
    items.map((item) => item.text),
  );
  await expect(page.getByTestId('brief-restricted')).toHaveText(['ZZPL: restricted, not shown']);
  const starters = await page.getByTestId('starters').boundingBox();
  const brief = await panel.boundingBox();
  expect(brief!.y).toBeGreaterThan(starters!.y + starters!.height);
  // The keyboard reaches the last question of the brief, in the scroll box of the empty screen.
  const last = page.getByTestId('brief-question').last();
  await last.focus();
  await expect(last).toBeInViewport();
});
