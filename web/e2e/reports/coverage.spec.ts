import { expect, test } from '../support/app';
import { open, sentTurns } from './open';

test('A restricted row: no value of the company is on the screen', async ({ page }) => {
  await open(page, '/coverage');
  await expect(page.getByTestId('coverage-row')).toHaveCount(5);
  const row = page.getByTestId('coverage-row').filter({ hasText: 'Sample Bank Co.' });
  await expect(row.locator('td')).toHaveText([
    'ZZBK',
    'Banks',
    'Restricted',
    'Not shown',
    'Not shown',
    'Not shown',
    'Not shown',
    'Not shown',
  ]);
  const open_ = page.getByTestId('coverage-row').filter({ hasText: 'Sample Rail Co.' });
  await expect(open_).toContainText('USD 38.00');
  await expect(open_).toContainText('26 Sep 2025');
  await expect(page.getByTestId('restricted-count')).toHaveText('Restricted, not counted: 2');
  await expect(page.getByTestId('coverage-footer')).toContainText('26 Sep 2025');

  // The rating of a restricted company must not show through a filter.
  await page.getByLabel('Analyst').selectOption('Analyst B');
  await expect(page.getByTestId('coverage-row')).toHaveCount(1);
  await expect(page.getByTestId('coverage-row')).toContainText('Sample Zinc Co.');
});

test('A model score beside the rating: two decimal places, a dash, and the footer line', async ({
  page,
}) => {
  await open(page, '/coverage');
  await expect(page.locator('thead th')).toHaveText([
    'Company',
    'Ticker',
    'Sector',
    'Rating',
    'Target',
    'Previous target',
    'Model score',
    'Last report',
    'Analyst',
  ]);
  const score = (company: string) =>
    page.getByTestId('coverage-row').filter({ hasText: company }).getByTestId('model-score');
  await expect(score('Sample Rail Co.')).toHaveText('0.62');
  await expect(score('Sample Rail Holdings Co.')).toHaveText('-0.20');
  await expect(score('Sample Zinc Co.')).toHaveText('–'); // no row in the model scores list
  await expect(score('Sample Bank Co.')).toHaveText('Not shown');
  await expect(page.getByTestId('model-scores-note')).toHaveText(
    'Model scores of 26 Sep 2025. A model score is between -1 and 1. It is a value of the ' +
      "firm's quantitative model and not a rating.",
  );
  // The screen gives the two values and no opinion on them.
  await expect(page.locator('[data-screen]')).not.toContainText(/agree|differ|contradict/i);
});

test('A source of a coverage answer is chosen: its number and its sentence are marked', async ({
  page,
}) => {
  await open(page, '/coverage');
  const place = page.getByTestId('coverage-ask');
  await place.getByRole('textbox').fill('What is the price target of ZZRL?');
  await place.getByRole('button', { name: 'Ask', exact: true }).click();
  await place.getByTestId('asked-evidence').click();
  const inList = place.getByTestId('source-no').first();
  const inAnswer = place.getByTestId('citation').first();
  const cited = place.locator('[data-testid="block"].cited');
  await expect(inAnswer).toHaveAttribute('aria-pressed', 'false');
  for (const number of [inList, inAnswer]) {
    await number.click();
    await expect(inList).toHaveAttribute('aria-pressed', 'true');
    await expect(inAnswer).toHaveAttribute('aria-pressed', 'true');
    await expect(cited).not.toHaveCount(0);
    await number.click(); // a second choice takes the mark away
    await expect(inList).toHaveAttribute('aria-pressed', 'false');
    await expect(cited).toHaveCount(0);
  }
  // The sentence is out of view: a choice in the list scrolls to it.
  await page.setViewportSize({ width: 1280, height: 320 });
  await inList.evaluate((number) => number.scrollIntoView({ block: 'start' }));
  await expect(inAnswer).not.toBeInViewport();
  await inList.click();
  await expect(cited.first()).toBeInViewport({ ratio: 1 });
});

test('A coverage question: the answer shows above the table, and its source opens the report', async ({
  page,
}) => {
  const sent = sentTurns(page);
  await open(page, '/coverage', 'p02');
  const place = page.getByTestId('coverage-ask');
  await place.getByRole('textbox').fill('What is the price target on ZZRL?');
  await place.getByRole('button', { name: 'Ask', exact: true }).click();
  const answer = place.getByTestId('block').filter({ hasText: 'We raise our target to $38.00' });
  await answer.getByTestId('citation').click();
  expect(sent).toEqual([
    {
      origin: 'coverage',
      question: 'What is the price target on ZZRL?',
      conversation_id: null,
      suggestion_id: null,
      suggestions: false, // the start value of the switch is off
    },
  ]);
  const source = place.locator('[data-testid=source][aria-current=true]');
  await expect(source).toBeFocused();
  await source.getByTestId('open-report').click();
  await expect(page).toHaveURL(/#\/reports\/RPT000124\?page=2$/);
  await expect(page.getByTestId('viewer-marked')).toBeVisible();
});

test('A user with no linked analyst: keeps a list with the keyboard only', async ({ page }) => {
  await open(page, '/coverage', 'p02');
  const names = page.getByTestId('my-name');
  await expect(page.getByTestId('my-names')).toContainText('No company is on your list.');
  await page.getByLabel('Add a company').focus();
  await page.keyboard.type('ZZRL');
  await expect(page.locator('mat-option')).toHaveCount(1);
  await page.keyboard.press('ArrowDown');
  await page.keyboard.press('Enter');
  await expect(names).toHaveText([/Sample Rail Co\./]);
  await expect(page.getByLabel('Add a company')).toHaveValue('');

  await page.reload();
  await expect(names).toHaveCount(1);
  await page.getByLabel('My names only').check();
  await expect(page.getByTestId('coverage-row')).toHaveCount(1);

  await page.getByRole('button', { name: 'Remove Sample Rail Co.' }).press('Enter');
  await expect(names).toHaveCount(0);
  await expect(page.getByLabel('Add a company')).toBeFocused();
  await expect(page.locator('[data-screen]')).toContainText(
    'Your list is empty. Add a company below.',
  );
  await expect(page.getByTestId('rating-mix')).toHaveCount(0);

  await page.getByTestId('undo').press('Enter');
  await expect(names).toHaveText([/Sample Rail Co\./]);
  await expect(page.getByRole('button', { name: 'Remove Sample Rail Co.' })).toBeFocused();
});

test('A linked analyst sees the list and cannot change it', async ({ page }) => {
  await open(page, '/coverage');
  await expect(page.getByTestId('my-name')).toHaveText([/ZZRL/, /ZZRH/, /ZZPL/]);
  await expect(page.getByTestId('my-names').getByRole('button')).toHaveCount(0);
  await expect(page.getByLabel('Add a company')).toHaveCount(0);
});

test('Back from a report: the filters of the coverage list are as they were', async ({ page }) => {
  await open(page, '/coverage');
  await page.getByTestId('filter-rating').selectOption('Buy');
  await page.getByLabel('Company or ticker').fill('ZZRL');
  await page.locator('mat-option').click();
  await expect(page.getByTestId('coverage-row')).toHaveCount(1);
  await expect(page).toHaveURL(/#\/coverage\?company=Sample%20Rail%20Co\.&rating=/);
  await page.getByTestId('coverage-row').getByRole('link').click();
  await expect(page).toHaveURL(/#\/reports\/RPT000124$/);
  await page.goBack();
  await expect(page.getByTestId('filter-rating').locator('option:checked')).toHaveText('Buy');
  await expect(page.getByLabel('Company or ticker')).toHaveValue('Sample Rail Co.');
  await expect(page.getByTestId('coverage-row')).toHaveCount(1);
});
