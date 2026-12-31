import { expect, test } from '../support/app';
import { open, sentTurns } from './open';

test('By attributes: a company from the type-ahead and a type filter the list', async ({ page }) => {
  await open(page, '/reports');
  await expect(page.getByTestId('report-row')).toHaveCount(5);

  // With the keyboard only: the arrow keys and Enter choose the company.
  await page.getByLabel('Company or ticker').focus();
  await page.keyboard.type('ZZRL');
  await expect(page.locator('mat-option')).toHaveText('Sample Rail Co. (ZZRL)');
  // The list opens in the overlay of the library, whose own font is not on this host.
  await expect(page.locator('mat-option')).toHaveCSS('font-family', /^"Source Sans 3"/);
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

test('By attributes: a typed ticker is a choice, and any other text is not searched', async ({
  page,
}) => {
  await open(page, '/reports');
  await expect(page.getByTestId('report-row')).toHaveCount(5);
  const company = page.getByLabel('Company or ticker');
  await company.fill('Sample');
  await company.press('Enter');
  await expect(page.getByTestId('company-problem')).toHaveText('Choose a company from the list.');
  await expect(company).toHaveValue('Sample');
  await expect(company).toBeFocused();
  await expect(page.getByTestId('report-row')).toHaveCount(5);

  await company.fill('zzrl');
  await company.press('Enter');
  await expect(company).toHaveValue('Sample Rail Co.');
  await expect(page.getByTestId('count')).toHaveText('2 reports, newest first');
});

test('By attributes: dates in the wrong order, then "Clear filters"', async ({ page }) => {
  await open(page, '/reports');
  const from = page.getByTestId('filter-from');
  const to = page.getByTestId('filter-to');
  // The two dates stand on one line.
  await page.setViewportSize({ width: 1440, height: 900 });
  expect((await from.boundingBox())!.y).toBe((await to.boundingBox())!.y);
  await from.fill('2025-09-26');
  await to.fill('2025-08-07');
  await page.getByTestId('search').click();
  await expect(page.getByTestId('dates-problem')).toHaveText(
    'The start date is after the end date.',
  );
  await expect(page.getByTestId('report-row')).toHaveCount(5);
  await page.getByTestId('clear-filters').click();
  await expect(from).toHaveValue('');
  await expect(page.getByTestId('dates-problem')).toHaveCount(0);
  await expect(page.getByTestId('clear-filters')).toHaveAttribute('aria-disabled', 'true');
});

test('By attributes: a part of the title or of the file name', async ({ page }) => {
  await open(page, '/reports');
  await page.getByLabel('Title or file name').fill('rpt000124.PDF');
  await page.getByTestId('search').click();
  await expect(page.getByTestId('report-row')).toHaveText([/Target raised after the September/]);

  // A reason and an industry: the industry comes from the coverage list.
  await page.getByLabel('Title or file name').fill('');
  await page.getByTestId('more-filters').click();
  await page.getByLabel('Report reason').selectOption('Company update');
  await page.getByLabel('Industry').selectOption('Railways');
  await page.getByTestId('search').click();
  await expect(page.getByTestId('report-row')).toHaveText([/Notes from the investor day/]);
});

test('Recent topics: kept, offered and cleared', async ({ page }) => {
  await open(page, '/reports');
  await page.getByTestId('topic').fill('grain volumes');
  await page.getByTestId('search-topic').click();

  await page.reload();
  await page.getByTestId('topic').click();
  await expect(page.locator('mat-option')).toHaveText(['grain volumes', 'Clear recent searches']);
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
      }
      stop(): void {
        this.onend?.();
      }
      abort(): void {
        // Nothing runs.
      }
    }
    Object.assign(window, { SpeechRecognition: Recognition, webkitSpeechRecognition: undefined });
  });
  await open(page, '/reports');
  // The microphone listens while the button is held.
  await page.getByRole('button', { name: 'Speak the topic' }).click({ delay: 400 });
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
  await page.getByTestId('more-filters').click();
  await page.getByLabel('Research area').selectOption('FICC');
  await page.getByTestId('search').click();
  await expect(page.getByTestId('report-row')).toHaveCount(1);
  await expect(page.getByTestId('report-row')).toContainText('Rates note');
  await expect(page.getByTestId('report-row').locator('td').nth(1)).toHaveText('');
});

test('No result: the filters stay', async ({ page }) => {
  await open(page, '/reports');
  await page.getByLabel('Report type').selectOption('Rates note');
  await page.getByTestId('more-filters').click();
  await page.getByLabel('Research area').selectOption('Equity');
  await page.getByTestId('search').click();
  await expect(page.getByTestId('count')).toHaveText(
    'No report matches. Filters in use: report type Rates note, research area Equity.',
  );
  await expect(page.getByLabel('Research area').locator('option:checked')).toHaveText('Equity');
  await page.getByTestId('clear-filters-empty').click();
  await expect(page.getByTestId('report-row')).toHaveCount(5);
  await expect(page.getByTestId('search')).toBeFocused();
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
    // A topic search asks for no follow-up, whatever the switch is.
    { origin: 'search', action: 'topic_search', question: 'grain harvest risk', suggestions: false },
  ]);
  await hit.getByRole('link').click();
  await expect(page).toHaveURL(/#\/reports\/RPT000124\?page=\d$/);
  await expect(page.getByTestId('viewer-marked')).toBeVisible();
});

test('Back to the report search: the filters, the page and the topic results are as they were', async ({
  page,
}) => {
  const sent = sentTurns(page);
  // What the screen reads from the server: the rows of the list, and a turn by its number.
  const rows: string[] = [];
  const turns: string[] = [];
  page.on('request', (request) => {
    const address = new URL(request.url());
    if (request.method() !== 'GET') return;
    if (address.pathname === '/api/reports') rows.push(address.search);
    if (/^\/api\/turns\/[0-9a-f-]+$/.test(address.pathname)) turns.push(address.pathname);
  });
  await open(page, '/reports', 'p02');
  await page.getByLabel('Company or ticker').fill('ZZRL');
  await page.locator('mat-option').click();
  await page.getByLabel('Report type').selectOption('Company report');
  await page.getByTestId('search').click();
  await expect(page.getByTestId('count')).toHaveText('2 reports, newest first');
  await page.getByLabel('Topic', { exact: true }).fill('grain harvest risk');
  await page.keyboard.press('Enter');
  await expect(page.getByTestId('report-hit')).toHaveCount(1);
  const filtered = rows.at(-1)!;
  expect(filtered).toContain('doc_kind=Company');
  expect(filtered).toContain('page=1');

  /** The screen as the user left it, from one more read of the rows and of the topic search. */
  async function asItWas(reads: number): Promise<void> {
    await expect(page.getByLabel('Company or ticker')).toHaveValue('Sample Rail Co.');
    await expect(page.getByLabel('Report type').locator('option:checked')).toHaveText(
      'Company report',
    );
    await expect(page.getByTestId('count')).toHaveText('2 reports, newest first');
    await expect(page.getByTestId('report-row')).toHaveText([/26 Sep 2025/, /7 Aug 2025/]);
    await expect(page.getByLabel('Topic', { exact: true })).toHaveValue('grain harvest risk');
    await expect(page.getByTestId('report-hit')).toHaveCount(1);
    await expect(page.getByTestId('report-hit').locator('mark')).not.toBeEmpty();
    expect(rows.filter((query) => query === filtered)).toHaveLength(1 + reads);
    expect(turns).toHaveLength(reads);
  }

  // A report of the list, and the Back button of the browser.
  await page.getByRole('link', { name: 'ZZRL: Notes from the investor day' }).click();
  await expect(page).toHaveURL(/#\/reports\/RPT000125$/);
  await page.goBack();
  await asItWas(1);

  // A report of the topic results, and the link "Back to reports".
  await page.getByTestId('report-hit').getByRole('link').click();
  await expect(page).toHaveURL(/#\/reports\/RPT000124\?page=\d$/);
  await page.getByRole('link', { name: 'Back to reports' }).click();
  await asItWas(2);

  // Another screen, and the link "Reports" of the navigation.
  const navigation = page.getByTestId('navigation');
  await navigation.getByRole('link', { name: 'Coverage and ratings' }).click();
  await expect(page.getByTestId('coverage-row')).toHaveCount(5);
  await navigation.getByRole('link', { name: 'Reports' }).click();
  await asItWas(3);

  // The topic search was read each time: one turn was sent, and one turn was read.
  expect(sent).toHaveLength(1);
  expect(new Set(turns).size).toBe(1);

  // A reload of the page starts fresh: the place was in memory only.
  await page.reload();
  await expect(page.getByTestId('report-row')).toHaveCount(5);
  await expect(page.getByLabel('Company or ticker')).toHaveValue('');
  await expect(page.getByLabel('Topic', { exact: true })).toHaveValue('');
  await expect(page.getByTestId('report-hit')).toHaveCount(0);
});

test('No result: a topic that no report covers', async ({ page }) => {
  await open(page, '/reports', 'p02');
  await page.getByLabel('Topic', { exact: true }).fill('zebra umbrella');
  await page.keyboard.press('Enter');
  await expect(page.getByTestId('topic-empty')).toHaveText(
    'No report matches. Try other words, or a wider topic.',
  );
  await expect(page.getByLabel('Topic', { exact: true })).toHaveValue('zebra umbrella');
});

test('The search of the header searches the topic once, on this screen and from another', async ({
  page,
}) => {
  await open(page, '/coverage');
  const sent: string[] = [];
  page.on('request', (request) => {
    if (request.method() === 'POST' && request.url().endsWith('/api/turns')) sent.push('turn');
  });
  const field = page.getByTestId('header-search');
  await field.fill('grain traffic');
  await field.press('Enter');
  await expect(page.getByTestId('topic')).toHaveValue('grain traffic');
  await expect(page.getByTestId('report-hit').first()).toBeVisible();
  await field.fill('wage talks');
  await field.press('Enter');
  await expect(page.getByTestId('topic')).toHaveValue('wage talks');
  await expect(page.getByTestId('topic-busy')).toHaveCount(0);
  expect(sent).toHaveLength(2);
  await page.reload();
  await expect(page.getByTestId('report-row').first()).toBeVisible();
  expect(sent).toHaveLength(2);
});
