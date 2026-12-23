import type { Page } from '@playwright/test';

import { REPORT, TURN } from '../../src/app/shared/report-viewer/sample-replies';
import { expect, test } from '../support/app';
import { answerForTheServer, pdf, refuse, turnReplies } from './server';

const FILE = { 'GET /api/reports/RPT000123/file': pdf('RPT000123') };
const DETAIL = { 'GET /api/reports/RPT000123': REPORT };

/** The words of a page of the PDF that is on the screen. */
const pdfPage = (page: Page, number: number) =>
  page.locator(`.pdfViewer .page[data-page-number="${number}"]`);

// The server is answered for here: move this test to the real server when S4 is done.
test('The summary: the report opens with its header, its summary and its PDF', async ({ page }) => {
  const sent: unknown[] = [];
  await answerForTheServer(page, { ...DETAIL, ...FILE, ...turnReplies(TURN, sent) });
  await page.goto('/#/reports/RPT000123');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(REPORT.title);
  await expect(page.getByTestId('summary-text')).toHaveText(REPORT.summary!.text);
  await expect(page.getByTestId('summary-source')).toHaveText('Analyst summary');
  await expect(page.getByTestId('viewer-page')).toHaveText('· page 1 of 5');
  await expect(pdfPage(page, 1)).toContainText('Volume recovery supports a higher multiple');
  expect(sent).toEqual([]);
});

// The server is answered for here: move this test to the real server when S4 is done.
test('A page link: the viewer shows the page of a key fact and of the address', async ({ page }) => {
  await answerForTheServer(page, { ...DETAIL, ...FILE });
  await page.goto('/#/reports/RPT000123?page=4');
  await expect(page.getByTestId('viewer-page')).toHaveText('· page 4 of 5');
  await expect(pdfPage(page, 4)).toContainText('Distribution of ratings');
  await expect(pdfPage(page, 4)).toBeInViewport({ ratio: 0.5 });

  await page.getByTestId('key-fact').last().getByRole('button').click();
  await expect(page.getByTestId('viewer-page')).toHaveText('· page 3 of 5');
  await expect(pdfPage(page, 3)).toBeInViewport({ ratio: 0.5 });

  await page.getByTestId('viewer-previous').click();
  await expect(page.getByTestId('viewer-page')).toHaveText('· page 2 of 5');
  await expect(pdfPage(page, 2)).toBeInViewport();
});

// The server is answered for here: move this test to the real server when S5 and S6 are done.
test('A page link: a citation of an answer opens its page with the cited text marked', async ({
  page,
}) => {
  const sent: unknown[] = [];
  await answerForTheServer(page, { ...DETAIL, ...FILE, ...turnReplies(TURN, sent) });
  await page.goto('/#/reports/RPT000123');
  await expect(page.getByTestId('viewer-page')).toHaveText('· page 1 of 5');

  const ask = page.getByTestId('report-ask');
  await ask.getByRole('textbox').fill('What is the target based on?');
  await ask.getByRole('button', { name: 'Ask', exact: true }).click();
  await expect(ask.getByTestId('text')).toHaveText(TURN.blocks[0].text);
  expect(sent).toEqual([
    {
      origin: 'report',
      question: 'What is the target based on?',
      scope: { document_id: 'RPT000123' },
      conversation_id: null,
      suggestion_id: null,
    },
  ]);

  await ask.getByTestId('citation').click();
  await expect(page.getByTestId('viewer-page')).toHaveText('· page 3 of 5');
  await expect(pdfPage(page, 3).locator('.highlight').first()).toBeInViewport();
});

// The server is answered for here: move this test to the real server when S5 and S6 are done.
test('From a report to all reports: the ask screen sends the question with no scope', async ({
  page,
}) => {
  const sent: { scope?: unknown; question?: string }[] = [];
  const declined = {
    ...TURN,
    status: 'declined' as const,
    blocks: [],
    sources: [],
    decline: {
      reason: 'no_evidence' as const,
      text: 'This report does not cover that. No answer is shown from outside the report.',
      offer: { kind: 'ask_all_reports' as const, options: [] },
    },
  };
  await answerForTheServer(page, {
    ...DETAIL,
    ...FILE,
    'GET /api/conversations': { items: [] },
    ...turnReplies(declined, sent),
  });
  await page.goto('/#/reports/RPT000123');
  const ask = page.getByTestId('report-ask');
  await ask.getByRole('textbox').fill('What is the target based on?');
  await ask.getByRole('button', { name: 'Ask', exact: true }).click();
  await ask.getByTestId('ask-all-reports').click();
  await expect(page).toHaveURL(/#\/ask$/);
  await expect.poll(() => sent.length).toBe(2);
  expect(sent[1].question).toBe('What is the target based on?');
  expect(sent[1].scope ?? null).toBeNull();
});

// The server is answered for here: move this test to the real server when S4 is done.
test('A restricted report: the screen names nothing of it', async ({ page }) => {
  await answerForTheServer(page, { 'GET /api/reports/RPT000301': refuse(403, 'restricted') });
  await page.goto('/#/reports/RPT000301');
  await expect(page.getByTestId('report-not-available')).toHaveText('This report is not available.');
  await expect(page.getByTestId('report-viewer')).toHaveCount(0);
  await expect(page.locator('main')).not.toContainText('Text of the server.');
});

// The server is answered for here: no route of the real server fails on request.
test('A call fails: the report opens after "Try again"', async ({ page }) => {
  let calls = 0;
  await answerForTheServer(page, {
    ...FILE,
    'GET /api/reports/RPT000123': (route) =>
      (calls += 1) === 1 ? refuse(500, 'service_problem')(route) : route.fulfill({ json: REPORT }),
  });
  await page.goto('/#/reports/RPT000123');
  await expect(page.getByTestId('load-failed')).toContainText('This could not be loaded.');
  await page.getByRole('button', { name: 'Try again' }).click();
  await expect(page.getByTestId('report-title')).toHaveText(REPORT.title);
});

// The server is answered for here: move this test to the real server when S4 is done.
test('Keyboard only: the page buttons and the PDF are reached and work', async ({ page }) => {
  await answerForTheServer(page, { ...DETAIL, ...FILE });
  await page.goto('/#/reports/RPT000123');
  await expect(page.getByTestId('viewer-page')).toHaveText('· page 1 of 5');
  await page.getByTestId('summary-page').first().focus();
  await page.keyboard.press('Tab');
  await expect(page.getByTestId('summary-page').last()).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(page.getByTestId('viewer-page')).toHaveText('· page 2 of 5');

  // The keys of the page still belong to the page: the viewer takes none of them.
  const box = page.getByTestId('report-ask').getByRole('textbox');
  await box.focus();
  await page.keyboard.type('n p j k');
  await expect(box).toHaveValue('n p j k');
  await expect(page.getByTestId('viewer-page')).toHaveText('· page 2 of 5');
});
