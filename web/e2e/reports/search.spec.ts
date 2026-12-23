import {
  FACETS,
  HIT,
  RAIL,
  RAIL_ITEM,
  RATES_ITEM,
  TURN,
} from '../../src/app/shared/report-viewer/sample-replies';
import { expect, test } from '../support/app';
import { answerForTheServer, turnReplies } from './server';

const FACET_REPLY = { 'GET /api/reports/facets': FACETS };
const list = (items: object[]) => ({ total: items.length, page: 1, page_size: 20, items });

// The server is answered for here: move this test to the real server when S4 is done.
test('By attributes: a company from the type-ahead and a type filter the list', async ({ page }) => {
  const queries: string[] = [];
  await answerForTheServer(page, {
    ...FACET_REPLY,
    'GET /api/companies': { items: [RAIL] },
    'GET /api/reports': (route, request) => {
      queries.push(new URL(request.url()).search);
      return route.fulfill({ json: list([RAIL_ITEM]) });
    },
  });
  await page.goto('/#/reports');
  await expect(page.getByTestId('report-row')).toHaveCount(1);

  // With the keyboard only: the arrow keys and Enter choose the company.
  await page.getByLabel('Company or ticker').focus();
  await page.keyboard.type('Sample');
  await expect(page.locator('mat-option')).toHaveText('Sample Rail Co. (ZZRL)');
  await page.keyboard.press('ArrowDown');
  await page.keyboard.press('Enter');
  await expect(page.getByLabel('Company or ticker')).toHaveValue('Sample Rail Co.');
  await page.getByLabel('Report type').selectOption('Company report');
  await page.getByTestId('search').click();
  await expect.poll(() => queries.length).toBe(2);
  expect(Object.fromEntries(new URLSearchParams(queries[1]))).toEqual({
    company: 'ZZRL:XZZA',
    doc_kind: 'Company report',
    page: '1',
    page_size: '20',
  });
  await expect(page.getByRole('link', { name: RAIL_ITEM.title })).toHaveAttribute(
    'href',
    /#\/reports\/RPT000124$/,
  );
});

test.describe('10 hours ahead of UTC', () => {
  test.use({ timezoneId: 'Australia/Brisbane' });

  // The server is answered for here: move this test to the real server when S4 is done.
  test('A browser in another time zone: the table and the filter keep to UTC', async ({ page }) => {
    await answerForTheServer(page, {
      ...FACET_REPLY,
      // Filters as docs/specs/11-lookups.md says: a day is a UTC day.
      'GET /api/reports': (route, request) => {
        const query = new URL(request.url()).searchParams;
        const day = RAIL_ITEM.published_at.slice(0, 10);
        const kept =
          day >= (query.get('published_from') ?? day) && day <= (query.get('published_to') ?? day);
        return route.fulfill({ json: list(kept ? [RAIL_ITEM] : []) });
      },
    });
    await page.goto('/#/reports');
    await expect(page.getByTestId('report-row').first()).toContainText('26 Sep 2025');
    await page.getByTestId('filter-from').fill('2025-09-26');
    await page.getByTestId('filter-to').fill('2025-09-26');
    const reply = page.waitForResponse(/published_from=2025-09-26.*published_to=2025-09-26/);
    await page.getByTestId('search').click();
    await reply;
    await expect(page.getByTestId('report-row')).toHaveCount(1);
  });
});

// The server is answered for here: move this test to the real server when S4 is done.
test('Only FICC reports: the filter lists a report with no company', async ({ page }) => {
  await answerForTheServer(page, {
    ...FACET_REPLY,
    'GET /api/reports': (route, request) => {
      const area = new URL(request.url()).searchParams.get('research_area');
      const items = area === 'ficc' ? [RATES_ITEM] : [RAIL_ITEM, RATES_ITEM];
      return route.fulfill({ json: list(items) });
    },
  });
  await page.goto('/#/reports');
  await expect(page.getByTestId('report-row')).toHaveCount(2);
  await page.getByLabel('Research area').selectOption('FICC');
  await page.getByTestId('search').click();
  await expect(page.getByTestId('report-row')).toHaveCount(1);
  await expect(page.getByTestId('report-row').locator('td').nth(1)).toHaveText('');
});

// The server is answered for here: move this test to the real server when S5 and S6 are done.
test('By topic: a result opens the report at the page of the passage', async ({ page }) => {
  const sent: unknown[] = [];
  await answerForTheServer(page, {
    ...FACET_REPLY,
    'GET /api/reports': list([]),
    ...turnReplies({ ...TURN, origin: 'search', sources: [], blocks: [HIT] }, sent),
  });
  await page.goto('/#/reports');
  await expect(page.getByTestId('count')).toHaveText('No report matches.');
  await page.getByLabel('Topic', { exact: true }).fill('grain volume risk');
  await page.keyboard.press('Enter');
  const hit = page.getByTestId('report-hit');
  await expect(hit.locator('mark')).toHaveText('a grain harvest below the five-year average');
  await expect(hit.getByTestId('relevance')).toContainText('3.6 of 4');
  await expect(page.getByTestId('by-topic')).toContainText(
    'Passages that score below 2.0 of 4 are not shown.',
  );
  expect(sent).toEqual([
    { origin: 'search', action: 'topic_search', question: 'grain volume risk' },
  ]);
  await hit.getByRole('link').click();
  await expect(page).toHaveURL(/#\/reports\/RPT000123\?page=3$/);
});
