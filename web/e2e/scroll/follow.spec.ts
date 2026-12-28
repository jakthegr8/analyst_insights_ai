import type { Locator, Page } from '@playwright/test';

import type { Turn } from '../../src/app/core/api.types';
import { block, source, suggestion, turn } from '../../src/app/shared/answer/samples';
import { openAs } from '../ask/server';
import { expect, test } from '../support/app';

// "The view goes to what changed" (docs/specs/09-web-ui.md). The page gets its turns from here,
// event by event, so no question goes to the server. The window is that of a laptop.

test.use({ viewport: { width: 1440, height: 780 } });

const CONVERSATION = '5a0d7c44-93a1-4f0e-8f65-0c6b2f8d9e20';
const id = (no: number) => `0b6f1c1e-2f0a-4c57-9d58-${String(no).padStart(12, '0')}`;

const sentence = (seq: number) =>
  block({ seq, text: `Sentence ${seq}. ${'The volumes of the carrier rose again. '.repeat(5)}` });
const sentences = (count: number) => Array.from({ length: count }, (_, at) => sentence(at + 1));
const longTurn = (no: number, given: Partial<Turn> = {}): Turn =>
  turn({
    turn_id: id(no),
    conversation_id: CONVERSATION,
    question: `Question ${no}?`,
    blocks: sentences(12),
    sources: [source()],
    suggestions: [],
    ...given,
  });

/** Takes the place of the server for turns. `send` gives one event to the turn that runs. */
async function turnsFromHere(page: Page): Promise<(event: string, data: unknown) => Promise<void>> {
  let count = 0;
  await page.route('**/api/turns', (route) =>
    route.fulfill({
      status: 202,
      json: { turn_id: id((count += 1)), conversation_id: CONVERSATION },
    }),
  );
  // The report screen shows the earlier questions of the user: p01 has none here.
  await page.route('**/api/conversations', (route) => route.fulfill({ json: { items: [] } }));
  await page.route('**/api/turns/*/suggestions', (route) =>
    route.fulfill({
      json: {
        items: [1, 2, 3].map((no) => ({
          ...suggestion,
          suggestion_id: `s${no}`,
          text: `Follow-up ${no}?`,
        })),
      },
    }),
  );
  await page.addInitScript(() => {
    class Stream extends EventTarget {
      onerror = null;
      constructor() {
        super();
        (window as unknown as { aiaStream: Stream }).aiaStream = this;
      }
      close = () => undefined;
    }
    (window as unknown as { EventSource: unknown }).EventSource = Stream;
  });
  let last = 0;
  return (event, data) =>
    page.evaluate(
      ([name, text, lastEventId]) => {
        const { aiaStream } = window as unknown as { aiaStream: EventTarget };
        aiaStream.dispatchEvent(new MessageEvent(name, { data: text, lastEventId }));
        // Two frames: the text is on the screen, and the view had its time to follow.
        return new Promise<void>((done) =>
          requestAnimationFrame(() => requestAnimationFrame(() => setTimeout(done, 20))),
        );
      },
      [event, JSON.stringify(data), String((last += 1))] as const,
    );
}

/** Asks in the box, and waits until the turn with this number shows. */
async function askHere(page: Page, no: number): Promise<void> {
  await page.getByTestId('question').fill(`Question ${no}?`);
  await page.getByTestId('question').press('Enter');
  await expect(page.getByTestId('status')).toBeVisible();
}

const text = (page: Page, seq: number): Locator =>
  page.getByTestId('text').filter({ hasText: `Sentence ${seq}.` }).first();

const SCREENS = [
  { name: 'chat', route: '/chat' },
  { name: 'report', route: '/reports/RPT000124' },
  { name: 'coverage', route: '/coverage' },
];

for (const { name, route } of SCREENS) {
  test(`An answer grows past the lower end of the window: ${name}`, async ({ page }) => {
    const send = await turnsFromHere(page);
    await openAs(page, 'p01', route);
    await askHere(page, 1);
    await expect(page.getByTestId('status')).toBeInViewport({ ratio: 1 });
    for (const item of sentences(12)) {
      await send('block', item);
      await expect(text(page, item.seq), `sentence ${item.seq}`).toBeInViewport({ ratio: 0.9 });
    }
    // The end of the answer shows, with the switch, and the suggestions when they come.
    await send('done', longTurn(1));
    const part = page.getByTestId('suggestions');
    // The column of the report screen is narrow: the sources and the checks, which come in one
    // piece, are higher than the view there, and the view stays at their start.
    if (name === 'report') await part.scrollIntoViewIfNeeded();
    await expect(part.getByTestId('suggestions-switch')).toBeInViewport();
    await part.getByTestId('suggestions-switch').click();
    await expect(part.getByText('Follow-up 3?')).toBeInViewport({ ratio: 1 });

    // A follow-up of the end of the page: the view goes to its question.
    await part.getByText('Follow-up 3?').click();
    await expect(page.getByTestId('status')).toBeInViewport({ ratio: 1 });
  });

  test(`The sentences come faster than the view glides: ${name}`, async ({ page }) => {
    const send = await turnsFromHere(page);
    await openAs(page, 'p01', route);
    await askHere(page, 1);
    for (const item of sentences(12)) await send('block', item);
    await expect(text(page, 12)).toBeInViewport({ ratio: 0.9 });
  });

  test(`The user scrolled up while an answer grows: ${name}`, async ({ page }) => {
    const send = await turnsFromHere(page);
    await openAs(page, 'p01', route);
    await askHere(page, 1);
    for (const item of sentences(9)) await send('block', item);
    await text(page, 5).hover();
    await page.mouse.wheel(0, -400);
    const top = () => text(page, 2).evaluate((part) => Math.round(part.getBoundingClientRect().top));
    await page.waitForTimeout(300); // the wheel moves the view for a moment
    const before = await top();
    await send('block', sentence(10));
    await send('block', sentence(11));
    expect(await top()).toBe(before);
    // Back at the end, the view follows again.
    await page.mouse.wheel(0, 5000);
    await page.waitForTimeout(300);
    if (name === 'chat') {
      await send('block', sentence(12));
      await expect(text(page, 12)).toBeInViewport({ ratio: 0.9 });
    }
  });
}

test('An answer comes in one piece: it shows from its first line', async ({ page }) => {
  const send = await turnsFromHere(page);
  await openAs(page, 'p01', '/chat');
  await askHere(page, 1);
  await send('done', longTurn(1, { blocks: sentences(20) }));
  await expect(text(page, 1)).toBeInViewport({ ratio: 1 });
});

for (const { name, route } of SCREENS) {
  test(`A question is asked again from an earlier turn: ${name}`, async ({ page }) => {
    const send = await turnsFromHere(page);
    await openAs(page, 'p01', route);
    await askHere(page, 1);
    await send('failed', { error: { code: 'service_problem', message: '' } });
    // The coverage screen shows one turn at a time.
    for (const no of name === 'coverage' ? [] : [2, 3]) {
      await askHere(page, no);
      await send('done', longTurn(no));
    }
    const sent = page.waitForRequest((request) => request.url().endsWith('/api/turns'));
    await page.getByTestId('ask-again').click();
    expect((await sent).postDataJSON()).toMatchObject({
      question: 'Question 1?',
      conversation_id: CONVERSATION,
    });
    await expect(page.getByTestId('status')).toBeInViewport({ ratio: 1 });
  });
}

test('A new screen shows from its start', async ({ page }) => {
  await openAs(page, 'p01', '/coverage');
  await expect(page.getByTestId('coverage-row').first()).toBeVisible();
  await page.getByTestId('coverage-footer').scrollIntoViewIfNeeded();
  await page.locator('main').evaluate((main) => main.scrollIntoView({ block: 'end' }));
  await page.evaluate(() => (location.hash = '#/reports/RPT000124'));
  await expect(page.getByTestId('report-title')).toBeInViewport({ ratio: 1 });
});

test('Another page of a list: the reports show from the first row', async ({ page }) => {
  const row = (no: number) => ({
    document_id: `RPT${String(no).padStart(6, '0')}`,
    title: `Report ${no}`,
    doc_kind: 'Company report',
    published_at: '2025-09-25T11:30:00Z',
    company_names: [],
    page_count: 2,
  });
  await page.route('**/api/reports?*', (route) => {
    const at = Number(new URL(route.request().url()).searchParams.get('page'));
    const items = Array.from({ length: 20 }, (_, index) => row((at - 1) * 20 + index + 1));
    return route.fulfill({ json: { items, total: 60, page: at, page_size: 20 } });
  });
  await openAs(page, 'p01', '/reports');
  await expect(page.getByTestId('report-row')).toHaveCount(20);
  // The first list moves nothing.
  expect(await page.evaluate(() => scrollY)).toBe(0);
  await page.getByTestId('by-attributes').getByTestId('next-page').click();
  await expect(page.getByTestId('report-row').first()).toContainText('Report 21');
  await expect(page.getByTestId('report-row').first()).toBeInViewport({ ratio: 1 });
});
