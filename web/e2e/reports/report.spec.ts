import type { Page } from '@playwright/test';

import { expect, test } from '../support/app';
import { open, sentTurns } from './open';
import { openAs } from '../ask/server';

/** A page of the PDF that is on the screen. */
const pdfPage = (page: Page, number: number) =>
  page.locator(`.pdfViewer .page[data-page-number="${number}"]`);

async function ask(page: Page, question: string) {
  const place = page.getByTestId('report-ask');
  await place.getByRole('textbox').fill(question);
  await place.getByRole('button', { name: 'Ask', exact: true }).click();
  return place;
}

test('The tags of a report: the header shows the reason and the industry', async ({ page }) => {
  await open(page, '/reports/RPT000124');
  await expect(page.getByTestId('report-reason')).toHaveText('Target change');
  await expect(page.getByTestId('report-industry')).toHaveText('Railways');
});

test('The title of the browser tab: each screen names itself', async ({ page }) => {
  await open(page, '/reports');
  await expect(page).toHaveTitle('Find reports · Analyst Insights AI');
  await page.goto('/#/coverage');
  await expect(page).toHaveTitle('Coverage and ratings · Analyst Insights AI');
  await page.goto('/#/chat');
  await expect(page).toHaveTitle('Ask · Analyst Insights AI');
  await page.goto('/#/reports/RPT000124');
  await expect(page).toHaveTitle(
    'ZZRL: Target raised after the September traffic data · Analyst Insights AI',
  );
});

test('Read aloud: the stored summary is read without its kind', async ({ page }) => {
  // A device with one voice of its own. The test keeps what the voice is asked to say.
  await page.addInitScript(() => {
    const said: string[] = [];
    const voice = { name: 'Local', lang: 'en-US', localService: true };
    Object.defineProperty(window, 'speechSynthesis', {
      value: {
        getVoices: () => [{ name: 'Network', lang: 'en-US', localService: false }, voice],
        speak: (speech: { text: string; voice: { name: string } }) =>
          said.push(`${speech.voice.name}: ${speech.text}`),
        cancel: () => undefined,
      },
    });
    Object.assign(window, {
      said,
      SpeechSynthesisUtterance: class {
        voice: unknown = null;
        lang = '';
        constructor(readonly text: string) {}
      },
    });
  });
  await open(page, '/reports/RPT000124');
  const button = page.getByTestId('summary').getByTestId('read-aloud');
  await button.click();
  await expect(button).toHaveText('Stop reading');
  const said = await page.evaluate(() => (window as unknown as { said: string[] }).said);
  expect(said).toHaveLength(1);
  expect(said[0]).toMatch(/^Local: \S/);
  expect(said[0]).not.toMatch(/Analyst summary|AI-generated/);
  await button.click();
  await expect(button).toHaveText('Read aloud');
});

test('The summary: the report opens with its header, its summary and its PDF', async ({ page }) => {
  const sent = sentTurns(page);
  await open(page, '/reports/RPT000124');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(
    'ZZRL: Target raised after the September traffic data',
  );
  await expect(page.getByTestId('report-header')).toContainText('26 Sep 2025');
  await expect(page.getByTestId('summary-text')).toContainText('Weekly carloads of Sample Rail Co.');
  await expect(page.getByTestId('summary-source')).toContainText('AI-generated summary');
  await expect(page.getByTestId('viewer-page')).toHaveText('· page 1 of 2');
  await expect(pdfPage(page, 1)).toContainText('September traffic');
  expect(sent).toEqual([]);
});

test('A page link: the viewer shows the page of a key fact and of the address', async ({ page }) => {
  await open(page, '/reports/RPT000125?page=4');
  await expect(page.getByTestId('viewer-page')).toHaveText('· page 4 of 4');
  await expect(pdfPage(page, 4)).toContainText('2024-12');
  await expect(pdfPage(page, 4)).toBeInViewport({ ratio: 0.4 });

  // From here the window moves in one step. The report opened with a glide to the viewer, and
  // this test jumps back to a key fact and presses it: before the end of that glide, Chrome
  // drops the glide that the press starts, and the viewer stays out of sight.
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.getByTestId('key-fact').last().getByRole('button').click();
  await expect(page.getByTestId('viewer-page')).toHaveText('· page 1 of 4');
  await expect(pdfPage(page, 1)).toBeInViewport({ ratio: 0.4 });

  await page.getByTestId('viewer-next').click();
  await expect(page.getByTestId('viewer-page')).toHaveText('· page 2 of 4');
  await expect(pdfPage(page, 2)).toBeInViewport();
});

test('The file comes after the viewer: the report still opens at the page of the address', async ({
  page,
}) => {
  // On the fakes the file is there before the viewer has started. Here it waits until the viewer
  // has started with no document: the order of a large file on a slow line.
  let send: () => void = () => undefined;
  const held = new Promise<void>((resolve) => (send = resolve));
  await page.route('**/api/reports/RPT000125/file', async (route) => {
    await held;
    await route.continue();
  });

  await open(page, '/reports/RPT000125?page=4');
  // pdf.js adds this input in the step that ends its start: the viewer is ready, with no file.
  await expect(page.locator('input.ngx-extended-pdf-viewer-file-input')).toHaveCount(1);
  await expect(page.getByTestId('report-viewer')).toContainText('Loading the report…');
  await expect(page.getByTestId('viewer-page')).toHaveCount(0);
  await expect(page.getByTestId('viewer-failed')).toHaveCount(0);

  send();
  await expect(page.getByTestId('viewer-page')).toHaveText('· page 4 of 4');
  await expect(pdfPage(page, 4)).toContainText('2024-12');
});

test('A report file that asks for a side bar: the page has the whole width of the viewer', async ({
  page,
}) => {
  // Some report files tell the viewer to open with their outline beside the page.
  await page.route('**/api/reports/RPT000125/file', async (route) => {
    const response = await route.fetch();
    const file = (await response.body()).toString('latin1');
    const asking = file.replace(/\/Type\s*\/Catalog/, '$& /PageMode /UseOutlines');
    expect(asking).not.toBe(file);
    await route.fulfill({ response, body: Buffer.from(asking, 'latin1') });
  });

  await open(page, '/reports/RPT000125');
  await expect(page.getByTestId('viewer-page')).toHaveText('· page 1 of 4');
  await expect(pdfPage(page, 1).locator('canvas')).toBeVisible();
  // The side bar opens in the step that ends the load: give it the time to come.
  await page.waitForTimeout(500);
  await expect(page.locator('#viewsManager')).toBeHidden();
  const viewer = (await page.locator('ngx-extended-pdf-viewer').boundingBox())!;
  const sheet = (await pdfPage(page, 1).boundingBox())!;
  expect(sheet.x).toBeGreaterThanOrEqual(viewer.x);
  expect(sheet.x + sheet.width).toBeLessThanOrEqual(viewer.x + viewer.width);
  expect(sheet.width).toBeGreaterThan(viewer.width * 0.9);
});

test('The full window: the report fills the window and comes back at the same page', async ({
  page,
}) => {
  await open(page, '/reports/RPT000125?page=3');
  await expect(page.getByTestId('viewer-page')).toHaveText('· page 3 of 4');
  const viewer = page.locator('ngx-extended-pdf-viewer');
  const small = (await viewer.boundingBox())!;

  await page.getByTestId('viewer-full').click();
  await expect(page.getByRole('dialog', { name: /^Report view/ })).toBeVisible();
  const { width, height } = page.viewportSize()!;
  const large = (await viewer.boundingBox())!;
  expect(large.width).toBeGreaterThan(width * 0.9);
  expect(large.height).toBeGreaterThan(height * 0.7);
  // Every control is in the window: the dialog itself needs no scroll.
  await expect(page.getByTestId('viewer-next')).toBeInViewport({ ratio: 1 });
  await expect(pdfPage(page, 3)).toBeInViewport();
  await expect(page.getByTestId('viewer-page')).toHaveText('· page 3 of 4');
  await page.getByTestId('viewer-next').click();
  await expect(page.getByTestId('viewer-page')).toHaveText('· page 4 of 4');

  await page.keyboard.press('Escape');
  await expect(page.getByTestId('viewer-full')).toHaveText('Full window');
  await expect(page.getByTestId('viewer-full')).toBeFocused();
  await expect(page.getByTestId('viewer-page')).toHaveText('· page 4 of 4');
  await expect(pdfPage(page, 4)).toBeInViewport();
  expect((await viewer.boundingBox())!.width).toBeCloseTo(small.width, 0);
});

test('Hide the summary: the report gets its room, at the same page', async ({ page }) => {
  // A laptop: in a smaller window the report stands under the summary, with the full width.
  await page.setViewportSize({ width: 1440, height: 780 });
  await open(page, '/reports/RPT000125?page=3');
  await expect(page.getByTestId('viewer-page')).toHaveText('· page 3 of 4');
  const sheetWidth = async () => (await pdfPage(page, 3).boundingBox())!.width;
  const before = await sheetWidth();

  await page.getByRole('button', { name: 'Hide summary' }).click();
  await expect(page.getByTestId('summary-text')).toBeHidden();
  await expect(page.getByTestId('report-ask')).toBeVisible();
  await expect.poll(sheetWidth).toBeGreaterThan(before * 1.1);
  await expect(page.getByTestId('viewer-page')).toHaveText('· page 3 of 4');

  await page.getByRole('button', { name: 'Show summary' }).click();
  await expect(page.getByTestId('summary-text')).toBeVisible();
  await expect.poll(sheetWidth).toBeCloseTo(before, 0);
});

test('A page link: a citation of an answer opens its page with the cited text marked', async ({
  page,
}) => {
  const sent = sentTurns(page);
  await open(page, '/reports/RPT000124');
  await expect(page.getByTestId('viewer-page')).toHaveText('· page 1 of 2');

  const place = await ask(page, 'What does the higher multiple reflect?');
  const answer = place.getByTestId('block').filter({ hasText: 'We raise our target to $38.00' });
  await answer.getByTestId('citation').click();
  await expect(page.getByTestId('viewer-page')).toHaveText('· page 2 of 2');
  const mark = pdfPage(page, 2).locator('.highlight').first();
  await expect(mark).toBeInViewport();
  // The tint and the line of the brand, with square corners: not the magenta of the library.
  const look = await mark.evaluate((element) => {
    const style = getComputedStyle(element);
    return [style.backgroundColor, style.borderRadius, style.boxShadow];
  });
  expect(look[0]).not.toContain('180, 0, 170');
  expect(look[1]).toBe('0px');
  expect(look[2]).toContain('inset');
  await expect(page.getByTestId('viewer-marked')).toBeVisible();
  expect(sent).toEqual([
    {
      origin: 'report',
      question: 'What does the higher multiple reflect?',
      scope: { document_id: 'RPT000124' },
      conversation_id: null,
      suggestion_id: null,
      suggestions: false, // the start value of the switch is off
    },
  ]);

  // The quote of the fact box is a table, with signs that the file does not have: it is marked too.
  await place.getByTestId('citation').first().click();
  await expect(page.getByTestId('viewer-page')).toHaveText('· page 1 of 2');
  await expect(pdfPage(page, 1).locator('.highlight').first()).toBeInViewport();
  await expect(page.getByTestId('viewer-marked')).toBeVisible();
});

test('A citation: the PDF stands in view, and under the text a control and Escape lead back', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  // Not p01: the other tests use the questions that this user may ask in a minute.
  await openAs(page, 'p02', '/reports/RPT000124');
  await expect(page.getByTestId('viewer-page')).toHaveText('· page 1 of 2');
  const place = await ask(page, 'What does the higher multiple reflect?');
  await expect(place.getByTestId('saved').first()).toBeVisible();
  const citation = place.getByTestId('citation').first();

  // Beside the text: the view keeps the sentence, and the PDF is there.
  await citation.click();
  await expect(citation).toBeInViewport();
  await expect(page.locator('ngx-extended-pdf-viewer')).toBeInViewport({ ratio: 0.8 });
  await expect(page.getByTestId('back-to-text')).toHaveCount(0);

  await citation.click(); // a second choice takes the mark away

  // Under the text.
  await page.setViewportSize({ width: 1180, height: 720 });
  for (const leave of [
    () => page.getByTestId('back-to-text').click(),
    () => page.keyboard.press('Escape'),
  ]) {
    await citation.click();
    await expect(page.getByTestId('back-to-text')).toBeFocused();
    await expect(page.getByTestId('viewer-marked')).toBeVisible();
    await page.waitForTimeout(800); // the glide ends, and the library goes to the mark
    await expect(page.getByTestId('back-to-text')).toBeInViewport({ ratio: 1 });
    await leave();
    await expect(citation).toBeFocused();
    await expect(citation).toBeInViewport();
  }
});

test('From a report to all reports: the ask screen sends the question with no scope', async ({
  page,
}) => {
  const sent = sentTurns(page);
  const question = 'How many new locomotives did the company order?';
  // Not RPT000124: p01 asks on it in another test, and a report shows the earlier questions.
  await open(page, '/reports/RPT000125');
  const place = await ask(page, question);
  await place.getByTestId('ask-all-reports').click();
  await expect(page).toHaveURL(/#\/chat/);
  await expect(page.getByTestId('decline')).toBeVisible();
  expect(sent.map((turn) => turn['question'])).toEqual([question, question]);
  expect(sent[1]['scope'] ?? null).toBeNull();
});

test('A restricted report: the screen names nothing of it', async ({ page }) => {
  await open(page, '/reports/RPT000301');
  await expect(page.getByTestId('report-not-available')).toHaveText('This report is not available.');
  await expect(page.getByTestId('report-viewer')).toHaveCount(0);
  await expect(page.locator('main')).not.toContainText('ZZBK');
});

test('A newer report exists: its link opens it', async ({ page }) => {
  await open(page, '/reports/RPT000125');
  await page.getByTestId('newer-report').click();
  await expect(page).toHaveURL(/#\/reports\/RPT000124$/);
  await expect(page.getByTestId('viewer-page')).toHaveText('· page 1 of 2');
  await expect(page.getByTestId('newer-report')).toHaveCount(0);
});

test('A call fails: the report opens after "Try again"', async ({ page }) => {
  // Answered here, once: the server cannot be made to fail.
  await page.route(
    '**/api/reports/RPT000124',
    (route) =>
      route.fulfill({
        status: 500,
        json: { error: { code: 'service_problem', message: 'Text of the server.' } },
      }),
    { times: 1 },
  );
  await open(page, '/reports/RPT000124');
  await expect(page.getByTestId('load-failed')).toContainText('This could not be loaded.');
  await expect(page.locator('main')).not.toContainText('Text of the server.');
  await page.getByRole('button', { name: 'Try again' }).click();
  await expect(page.getByTestId('report-title')).toBeVisible();
});

test('Keyboard only: the page buttons and the PDF are reached and work', async ({ page }) => {
  await open(page, '/reports/RPT000124');
  await expect(page.getByTestId('viewer-page')).toHaveText('· page 1 of 2');
  await expect(pdfPage(page, 2).locator('.textLayer')).toContainText('Valuation');
  // From the size button, Tab goes through the pages of the PDF, which come into sight.
  await page.getByTestId('viewer-full').focus();
  await page.keyboard.press('Tab');
  await page.keyboard.press('Tab');
  await expect(page.getByTestId('viewer-page')).toHaveText('· page 2 of 2');
  await page.keyboard.press('Tab');
  await expect(page.getByTestId('viewer-previous')).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(page.getByTestId('viewer-page')).toHaveText('· page 1 of 2');

  // The keys of the page still belong to the page: the viewer takes none of them.
  const box = page.getByTestId('report-ask').getByRole('textbox');
  await box.focus();
  await page.keyboard.type('n p j k');
  await expect(box).toHaveValue('n p j k');
  await expect(page.getByTestId('viewer-page')).toHaveText('· page 1 of 2');
});
