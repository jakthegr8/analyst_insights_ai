import {
  COVERAGE,
  MY_LIST,
  PIPELINES,
  RAIL,
  TURN,
} from '../../src/app/shared/report-viewer/sample-replies';
import { expect, test } from '../support/app';
import { answerForTheServer, turnReplies } from './server';

const READS = { 'GET /api/coverage': COVERAGE, 'GET /api/my-list': MY_LIST };

// The server is answered for here: move this test to the real server when S4 is done.
test('A restricted row: no value of the company is on the screen', async ({ page }) => {
  await answerForTheServer(page, READS);
  await page.goto('/#/coverage');
  const row = page.getByTestId('coverage-row').filter({ hasText: 'Sample Bank Co.' });
  await expect(row.locator('td')).toHaveText([
    'ZZBK',
    'Banks',
    'Restricted',
    'Not shown',
    'Not shown',
    'Not shown',
    'Not shown',
  ]);
  await expect(page.getByTestId('rating-count')).toHaveText(['Rating A 1', 'Rating B 0']);
  await expect(page.getByTestId('coverage-footer')).toContainText('25 Sep 2025');
});

// The server is answered for here: move this test to the real server when S5 and S6 are done.
test('A coverage question: the answer shows above the table, and its source opens the report', async ({
  page,
}) => {
  const sent: unknown[] = [];
  await answerForTheServer(page, {
    ...READS,
    ...turnReplies({ ...TURN, origin: 'coverage', scope: null }, sent),
  });
  await page.goto('/#/coverage');
  const ask = page.getByTestId('coverage-ask');
  await ask.getByRole('textbox').fill('What is the target based on?');
  await ask.getByRole('button', { name: 'Ask', exact: true }).click();
  await expect(ask.getByTestId('text')).toHaveText(TURN.blocks[0].text);
  expect(sent).toEqual([
    {
      origin: 'coverage',
      question: 'What is the target based on?',
      conversation_id: null,
      suggestion_id: null,
    },
  ]);
  await ask.getByTestId('citation').click();
  await expect(ask.getByTestId('source')).toBeFocused();
  await ask.getByTestId('open-report').click();
  await expect(page).toHaveURL(/#\/reports\/RPT000123\?page=3$/);
});

// The server is answered for here: move this test to the real server when S4 is done.
test('A user with no linked analyst: keeps a list with the keyboard only', async ({ page }) => {
  const stored: unknown[] = [];
  const known = [PIPELINES, RAIL];
  await answerForTheServer(page, {
    ...READS,
    'GET /api/companies': { items: [RAIL] },
    'PUT /api/my-list': (route, request) => {
      const { company_keys } = request.postDataJSON() as { company_keys: string[] };
      stored.push(company_keys);
      const companies = known.filter((company) => company_keys.includes(company.company_key));
      return route.fulfill({ json: { editable: true, companies } });
    },
  });
  await page.goto('/#/coverage');
  const names = page.getByTestId('my-name');
  await expect(names).toHaveCount(1);
  await page.getByLabel('Add a company').focus();
  await page.keyboard.type('Sample');
  await expect(page.locator('mat-option')).toHaveCount(1);
  await page.keyboard.press('ArrowDown');
  await page.keyboard.press('Enter');
  await expect(names).toHaveCount(2);
  await expect(page.getByLabel('Add a company')).toHaveValue('');
  await page.getByRole('button', { name: 'Remove Sample Pipelines Co.' }).press('Enter');
  await expect(names).toHaveText([/Sample Rail Co\./]);
  expect(stored).toEqual([['ZZPL:XZZA', 'ZZRL:XZZA'], ['ZZRL:XZZA']]);
});
