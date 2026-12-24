import { expect, test } from '../support/app';
import { open, sentTurns } from './open';

test('By attributes: a company from the type-ahead and a type filter the list', async ({ page }) => {
  await open(page, '/reports');
  await expect(page.getByTestId('report-row')).toHaveCount(5);

  // With the keyboard only: the arrow keys and Enter choose the company.
  await page.getByLabel('Company or ticker').focus();
  await page.keyboard.type('ZZRL');
  await expect(page.locator('mat-option')).toHaveText('Sample Rail Co. (ZZRL)');
  await page.keyboard.press('ArrowDown');
  await page.keyboard.press('Enter');
  await expect(page.getByLabel('Company or ticker')).toHaveValue('Sample Rail Co.');
  await page.getByLabel('Report type').selectOption('Company report');
  await page.getByTestId('search').click();
  await expect(page.getByTestId('count')).toHaveText('2 reports, newest first');
  await expect(page.getByTestId('report-row')).toHaveText([/26 Sep 2025/, /7 Aug 2025/]);

  await page.getByRole('link', { name: 'ZZRL: Notes from the investor day' }).click();
  await expect(page).toHaveURL(/#\/reports\/RPT000125$/);
});

test('By attributes: a part of the title or of the file name', async ({ page }) => {
  await open(page, '/reports');
  await page.getByLabel('Title or file name').fill('rpt000124.PDF');
  await page.getByTestId('search').click();
  await expect(page.getByTestId('report-row')).toHaveText([/Target raised after the September/]);

  // A reason and an industry: the industry comes from the coverage list.
  await page.getByLabel('Title or file name').fill('');
  await page.getByLabel('Report reason').selectOption('Company update');
  await page.getByLabel('Industry').selectOption('Railways');
  await page.getByTestId('search').click();
  await expect(page.getByTestId('report-row')).toHaveText([/Notes from the investor day/]);
});

test('Recent topics: kept, offered and cleared', async ({ page }) => {
  await open(page, '/reports');
  await page.getByTestId('topic').fill('grain volumes');
  await page.getByTestId('search-topic').click();
  await expect(page.getByTestId('clear-recent')).toBeVisible();

  await page.reload();
  await page.getByTestId('topic').click();
  await expect(page.locator('mat-option')).toHaveText('grain volumes');
  await page.keyboard.press('Escape');
  await page.getByTestId('clear-recent').click();
  await expect(page.getByTestId('clear-recent')).toHaveCount(0);
});

test('The microphone: the spoken topic fills the field and is not searched', async ({ page }) => {
  const sent = sentTurns(page);
  // A browser that recognises speech on the device, and hears one spelled ticker.
  await page.addInitScript(() => {
    class Recognition {
      static asked: unknown[] = [];
      static available(options: unknown): Promise<string> {
        Recognition.asked.push(options);
        return Promise.resolve('available');
      }
      static install(): Promise<boolean> {
        return Promise.resolve(true);
      }
      processLocally = false;
      onresult: ((event: unknown) => void) | null = null;
      onend: (() => void) | null = null;
      start(): void {
        (window as unknown as { heardLocally: boolean }).heardLocally = this.processLocally;
        const phrase = Object.assign([{ transcript: 'grain volumes of z z r l' }], { isFinal: true });
        this.onresult?.({ resultIndex: 0, results: [phrase] });
        this.onend?.();
      }
      abort(): void {
        // Nothing runs.
      }
    }
    Object.assign(window, { SpeechRecognition: Recognition, webkitSpeechRecognition: undefined });
  });
  await open(page, '/reports');
  await page.getByRole('button', { name: 'Speak the topic' }).click();
  await expect(page.getByTestId('topic')).toHaveValue('grain volumes of ZZRL');
  expect(await page.evaluate(() => (window as unknown as { heardLocally: boolean }).heardLocally)).toBe(
    true,
  );
  expect(sent).toEqual([]);
});

test.describe('14 hours ahead of UTC', () => {
  // The newest hour of a sample report is 12:00 UTC: 10 hours ahead, that is still the same day.
  // The unit tests hold the time of the specification.
  test.use({ timezoneId: 'Pacific/Kiritimati' });

  test('A browser in another time zone: the table and the filter keep to UTC', async ({ page }) => {
    await open(page, '/reports');
    const report = page.getByTestId('report-row').filter({ hasText: 'Notes from the investor day' });
    await expect(report).toContainText('7 Aug 2025');
    await page.getByTestId('filter-from').fill('2025-08-07');
    await page.getByTestId('filter-to').fill('2025-08-07');
    await page.getByTestId('search').click();
    await expect(page.getByTestId('report-row')).toHaveCount(1);
    await expect(report).toBeVisible();
  });
});

test('Only FICC reports: the filter lists a report with no company', async ({ page }) => {
  await open(page, '/reports');
  await page.getByLabel('Research area').selectOption('FICC');
  await page.getByTestId('search').click();
  await expect(page.getByTestId('report-row')).toHaveCount(1);
  await expect(page.getByTestId('report-row')).toContainText('Rates note');
  await expect(page.getByTestId('report-row').locator('td').nth(1)).toHaveText('');
});

test('No result: the filters stay', async ({ page }) => {
  await open(page, '/reports');
  await page.getByLabel('Report type').selectOption('Rates note');
  await page.getByLabel('Research area').selectOption('Equity');
  await page.getByTestId('search').click();
  await expect(page.getByTestId('count')).toHaveText('No report matches.');
  await expect(page.getByLabel('Research area').locator('option:checked')).toHaveText('Equity');
});

test('By topic: a result opens the report at the page of the passage', async ({ page }) => {
  const sent = sentTurns(page);
  await open(page, '/reports', 'p02');
  await page.getByLabel('Topic', { exact: true }).fill('grain harvest risk');
  await page.keyboard.press('Enter');
  const hit = page.getByTestId('report-hit');
  await expect(hit).toHaveCount(1);
  await expect(hit.locator('mark')).not.toBeEmpty();
  await expect(hit.getByTestId('relevance')).toContainText(/[234]\.\d of 4/);
  expect(sent).toEqual([
    // A first visit has the suggestions off.
    { origin: 'search', action: 'topic_search', question: 'grain harvest risk', suggestions: false },
  ]);
  await hit.getByRole('link').click();
  await expect(page).toHaveURL(/#\/reports\/RPT000124\?page=\d$/);
  await expect(page.getByTestId('viewer-marked')).toBeVisible();
});

test('No result: a topic that no report covers', async ({ page }) => {
  await open(page, '/reports', 'p02');
  await page.getByLabel('Topic', { exact: true }).fill('zebra umbrella');
  await page.keyboard.press('Enter');
  await expect(page.getByTestId('topic-empty')).toHaveText('No report matches.');
  await expect(page.getByLabel('Topic', { exact: true })).toHaveValue('zebra umbrella');
});
