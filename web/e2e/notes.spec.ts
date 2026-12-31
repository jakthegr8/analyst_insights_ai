import { randomUUID } from 'node:crypto';

import type { Page } from '@playwright/test';

import { accessibilityFindings } from './ask/accessibility';
import { openAs } from './ask/server';
import { expect, test } from './support/app';

// Private notes from end to end (docs/specs/19-notes-and-drafts.md): p01 has notes of its own,
// p03 only reads the samples.

async function chooseCompany(page: Page): Promise<void> {
  await page.getByTestId('notes-company').fill('ZZRL');
  await page.getByRole('option', { name: /ZZRL/ }).first().click();
}

/** Writes a typed note and waits until it is in the answers. */
async function writeNote(page: Page, title: string, text: string): Promise<void> {
  await openAs(page, 'p01', '/notes/new');
  await page.getByTestId('note-text').fill(text);
  await page.getByTestId('note-title').fill(title);
  await chooseCompany(page);
  await page.getByTestId('save-note').click();
  await expect(page.getByTestId('title')).toHaveText(title);
  await expect(page.getByTestId('ask-on-notes')).toBeVisible({ timeout: 20_000 });
}

test('A typed note answers a question, and the source opens its paragraph', async ({ page }) => {
  const title = `Site visit ${randomUUID().slice(0, 8)}`;
  const fact = 'The new siding at Northfield opens in March 2028.';
  await writeNote(page, title, `The visit took two hours.\n\n${fact}`);
  await expect(page.getByTestId('paragraphs').locator('li')).toHaveCount(2);

  await page.goto('/#/notes');
  const row = page.getByTestId('note-row').filter({ hasText: title });
  await expect(row.getByTestId('excerpt')).toContainText('The visit took two hours.');
  expect(await accessibilityFindings(page)).toEqual([]);

  // The question of the list goes to the chat, which asks it of the notes.
  await page.getByTestId('notes-question').fill('When does the new siding at Northfield open?');
  await page.getByTestId('notes-question').press('Enter');
  await expect(page.getByTestId('from-notes')).toHaveAttribute('aria-pressed', 'true');
  await expect(page.getByTestId('answered-from').last()).toContainText('your notes');
  await page.locator('.turn').last().getByTestId('citation').first().click();
  await expect(page.getByTestId('source-label').first()).toHaveText('My note');
  await page.getByTestId('open-note').first().click();
  await expect(page).toHaveURL(/\/notes\/[^?]+\?p=\d+$/);
  await expect(page.locator('.marked')).toBeVisible();
});

test('A deleted note comes back', async ({ page }) => {
  const title = `Short call ${randomUUID().slice(0, 8)}`;
  await writeNote(page, title, 'The company keeps its plan for the year.');
  await page.getByTestId('delete-note').click();
  await page.getByTestId('delete-yes').click();
  const row = page.getByTestId('deleted-row').filter({ hasText: title });
  await row.getByTestId('restore').click();
  await expect(page.getByTestId('restored')).toContainText(title);
  await expect(row).toHaveCount(0);
});

test('A model that is typed in full has a NAV and gives a draft', async ({ page }) => {
  await openAs(page, 'p01', '/notes/models/new');
  await page.getByTestId('model-name').fill('NAV of the sample mine');
  await chooseCompany(page);
  await page.getByTestId('model-metal').fill('Copper');
  await page.getByTestId('model-years').fill('2');
  await page.getByTestId('save-model').click();
  await expect(page.getByTestId('title')).toHaveText('NAV of the sample mine');
  // The page looks in the notes once. Each input is typed after it, whatever was found.
  await expect(page.getByTestId('model-said')).toHaveText('Your notes were read again.');

  for (const [name, values] of [
    ['output', ['40', '110']],
    ['capital_spending', ['180', '45']],
  ] as const) {
    await page.getByTestId(`change-${name}`).click();
    for (const [at, value] of values.entries()) await page.getByTestId('year').nth(at).fill(value);
    await page.getByTestId(`save-${name}`).click();
    await expect(page.getByTestId(`state-${name}`)).toContainText('Typed by you');
  }
  for (const [name, value] of [
    ['price', '4.50'],
    ['unit_cost', '2.10'],
    ['tax_rate', '27'],
    ['discount_rate', '8'],
    ['net_debt', '150'],
    ['shares', '210'],
  ]) {
    await page.getByTestId(`value-${name}`).fill(value);
    await page.getByTestId(`value-${name}`).press('Tab');
    await expect(page.getByTestId(`state-${name}`)).toContainText('Typed by you');
  }
  await expect(page.getByTestId('nav-per-share')).toHaveText(/^−?\d+\.\d\d$/);
  await expect(page.getByTestId('sensitivity').locator('tbody tr')).toHaveCount(5);
  expect(await accessibilityFindings(page)).toEqual([]);

  const workbook = page.waitForEvent('download');
  await page.getByTestId('workbook').click();
  expect((await workbook).suggestedFilename()).toBe('NAV of the sample mine.xlsx');

  await page.getByTestId('write-draft').click();
  await expect(page.getByTestId('sheet')).toBeVisible({ timeout: 30_000 });
  await expect(page.getByTestId('section-rating_and_target')).toContainText(
    'To be set by the analyst',
  );
  const word = page.waitForEvent('download');
  await page.getByTestId('word').click();
  expect((await word).suggestedFilename()).toMatch(/^Draft .+\.docx$/);
});

test('A shared account reads the samples and has no control that saves', async ({ page }) => {
  await openAs(page, 'p03', '/notes');
  await expect(page.getByTestId('samples-only')).toBeVisible();
  await expect(page.getByTestId('note-row').first()).toBeVisible();
  await expect(page.getByTestId('new-note')).toHaveCount(0);
  await expect(page.getByTestId('tab-deleted')).toHaveCount(0);
  expect(await accessibilityFindings(page)).toEqual([]);
  await page.getByTestId('note-row').first().getByRole('link').first().click();
  await expect(page.getByTestId('title')).toBeVisible();
  await expect(page.getByTestId('edit-note')).toHaveCount(0);
  await expect(page.getByTestId('delete-note')).toHaveCount(0);
});
