import { test, expect, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import { assertNoHorizontalOverflow } from './utils';

const annotation = (annotation_id: string, book_id: number, extra: Record<string, unknown> = {}) => ({
  annotation_id, book_id, display_kind: 'highlight', raw_type: 'highlight', highlighted_text: `Passage ${annotation_id}`,
  note_text: null, highlight_color: 'yellow', chapter_progress: 0.25, position_type: null, source: 'kobo',
  provenance: 'kobo_patch', attachments_state: 'empty', origin_device_id: 'clara', assigned_device_id: null,
  created_at: '2026-12-01T08:00:00+00:00', modified_at: '2026-12-02T08:00:00+00:00', ...extra,
});
const rows = [
  annotation('a1', 1, { display_kind: 'highlight_with_note', note_text: 'My thought' }),
  annotation('a2', 1, { display_kind: 'markup', raw_type: 'markup', highlighted_text: null, attachments_state: 'nonempty' }),
  annotation('a3', 1, { display_kind: 'unknown', raw_type: 'sticker', highlighted_text: null }),
  annotation('b1', 2, { source: 'webreader', provenance: null, origin_device_id: null, highlight_color: 'blue' }),
];
const books = {
  1: { id: 1, title: 'Anchor', cover_url: null, formats: ['EPUB'], count: 3, origins: [{ source: 'kobo', provenance: 'kobo_patch', count: 3 }] },
  2: { id: 2, title: 'Beacon', cover_url: null, formats: ['EPUB'], count: 1, origins: [{ source: 'webreader', provenance: null, count: 1 }] },
};

const stub = async (page: Page, available = rows) => {
  const requests: URLSearchParams[] = [];
  await page.route(/\/api\/annotations(\?.*)?$/, (route) => {
    const params = new URL(route.request().url()).searchParams;
    requests.push(params);
    const matching = available.filter((row) =>
      (!params.get('type') || row.display_kind === params.get('type'))
      && (!params.get('source') || row.source === params.get('source'))
      && (!params.get('q') || JSON.stringify(row).includes(params.get('q')!)));
    const totals = matching.reduce<Record<string, number>>((sum, row) => ({
      ...sum, [row.display_kind]: (sum[row.display_kind] ?? 0) + 1,
    }), {});
    return route.fulfill({ json: {
      annotations: matching, books, devices: {
        clara: { label: 'Clara', model: 'Clara BW', type: 'kobo' },
        retired: { label: 'Retired', model: null, type: 'kobo' },
      },
      filter_devices: ['clara'],
      totals_by_type: totals, orphaned_count: available.length ? 2 : 0, colors: ['blue', 'yellow'],
      sources: ['kobo', 'webreader'], has_unassigned: true, next_cursor: null,
    } });
  });
  return requests;
};

const openFromAccountMenu = async (page: Page) => {
  await page.getByRole('button', { name: /^Account: / }).click();
  await page.getByRole('banner').getByRole('link', { name: 'Highlights and notes', exact: true }).click();
};

test('the account menu opens the overview and books expand to their annotations', async ({ page }) => {
  await stub(page);
  await page.goto('/app/');
  await openFromAccountMenu(page);
  await expect(page).toHaveURL(/\/app\/annotations$/);
  await expect(page.getByRole('heading', { level: 1, name: 'Highlights and notes' })).toBeVisible();
  await expect(page.getByText('4 annotations', { exact: true })).toBeVisible();
  await expect(page.getByText('Not listed: 2 annotations of books that are no longer in the library.')).toBeVisible();
  await expect(page.getByText('Kobo sync: 3')).toBeVisible();
  await expect(page.getByText('Passage a1')).toHaveCount(0);

  await page.getByText('Anchor', { exact: true }).last().click();
  await expect(page.getByText('Passage a1')).toBeVisible();
  await expect(page.getByText('My thought')).toBeVisible();
  await expect(page.getByText('Handwritten markup, preview not available')).toBeVisible();
  await expect(page.getByText('Unknown annotation type “sticker”, preview not available')).toBeVisible();
  await expect(page.getByRole('link', { name: 'Open in reader' }).first()).toHaveAttribute('href', '/app/read/1?annotation=a1');
  await expect(page.getByRole('link', { name: 'All highlights and notes of this book' })).toHaveAttribute('href', '/app/book/1/annotations');

  await expect(page.getByRole('main')).toHaveCount(1);
  await assertNoHorizontalOverflow(page);
  const scan = await new AxeBuilder({ page }).include('main').analyze();
  expect(scan.violations.filter((item) => ['critical', 'serious'].includes(item.impact ?? ''))).toEqual([]);
});

test('the sidebar opens the overview and marks it as the current page', async ({ page }, testInfo) => {
  await stub(page);
  await page.goto('/app/');
  const openNavigation = async () => {
    if (testInfo.project.name === 'mobile') await page.getByRole('button', { name: /open navigation/i }).click();
  };
  const link = page.locator('[data-shelf-drag-nav]').getByRole('link', { name: 'Highlights and notes', exact: true });
  await openNavigation();
  await expect(link).not.toHaveAttribute('aria-current', 'page');
  await link.click();
  await expect(page).toHaveURL(/\/app\/annotations$/);
  await expect(page.getByRole('heading', { level: 1, name: 'Highlights and notes' })).toBeVisible();
  await openNavigation();
  await expect(link).toHaveAttribute('aria-current', 'page');
});

test('filters reach the server, live in the URL and can be cleared', async ({ page }) => {
  const requests = await stub(page);
  await page.goto('/app/annotations');
  await page.getByLabel('Source').selectOption('webreader');
  await expect(page).toHaveURL(/\?source=webreader$/);
  await expect(page.getByText('1 annotations', { exact: true })).toBeVisible();
  await expect(page.getByText('Passage b1')).toBeVisible();
  expect(requests[requests.length - 1].toString()).toBe('source=webreader');
  await page.getByText('Export', { exact: true }).click();
  await expect(page.getByRole('link', { name: 'CSV', exact: true }))
    .toHaveAttribute('href', '/api/annotations/export.csv?source=webreader');

  await page.getByRole('searchbox', { name: 'Search', exact: true }).fill('nowhere');
  await expect(page).toHaveURL(/source=webreader&q=nowhere$/);
  await expect(page.getByText('No annotation matches these filters.')).toBeVisible();
  await page.getByRole('button', { name: 'Clear filters' }).click();
  await expect(page).toHaveURL(/\/app\/annotations$/);
  await expect(page.getByRole('searchbox', { name: 'Search', exact: true })).toHaveValue('');
  await expect(page.getByText('4 annotations', { exact: true })).toBeVisible();

  await page.goto('/app/annotations?type=markup');
  await expect(page.getByLabel('Type')).toHaveValue('markup');
  await expect(page.getByText('Handwritten markup, preview not available')).toBeVisible();
});

test('opening the overview again from the menu drops the previous search', async ({ page }) => {
  await stub(page);
  await page.goto('/app/annotations?q=b1');
  const search = page.getByRole('searchbox', { name: 'Search', exact: true });
  await expect(search).toHaveValue('b1');
  await openFromAccountMenu(page);
  await expect(search).toHaveValue('');
  await expect(page.getByText('4 annotations', { exact: true })).toBeVisible();
  await expect(page).toHaveURL(/\/app\/annotations$/);
});

test('only devices that can match are offered as filters', async ({ page }) => {
  await stub(page);
  await page.goto('/app/annotations');
  await expect(page.getByLabel('Device').locator('option')).toHaveText(['All', 'Clara', 'Unknown device']);
});

test('coming back to the overview refreshes it even while more pages are waiting', async ({ page }) => {
  let title = 'Before the edit';
  await page.route(/\/api\/annotations(\?.*)?$/, async (route) => {
    const isNextPage = new URL(route.request().url()).searchParams.has('cursor');
    const served = title;
    await new Promise((resolve) => setTimeout(resolve, isNextPage ? 3000 : 500));
    await route.fulfill({ json: {
      annotations: [isNextPage ? rows[3] : rows[0]],
      books: isNextPage ? { 2: books[2] } : { 1: { ...books[1], title: served } },
      devices: {}, filter_devices: [], totals_by_type: { highlight: 2 }, orphaned_count: 0, colors: [], sources: [],
      has_unassigned: true, next_cursor: isNextPage ? null : 'next',
    } }).catch(() => undefined);
  });
  await page.goto('/app/annotations');
  await expect(page.getByText('Before the edit', { exact: true }).last()).toBeVisible();
  await page.getByRole('link', { name: 'Calibre-Web NextGen' }).first().click();
  await expect(page).not.toHaveURL(/annotations/);
  title = 'After the edit';
  await page.goBack();
  await expect(page.getByText('After the edit', { exact: true }).last()).toBeVisible({ timeout: 8000 });
});

test('an empty overview explains the Kobo upload rule and offers the full import', async ({ page }) => {
  await stub(page, []);
  await page.goto('/app/annotations');
  await expect(page.getByText(/A Kobo only uploads annotations that changed since its last sync/)).toBeVisible();
  await expect(page.getByText(/^Nothing here yet/)).toBeVisible();
  await expect(page.getByRole('link', { name: 'Import KoboReader.sqlite for a full copy' }).first())
    .toHaveAttribute('href', /\/annotations\/import$/);
});

test('a failed load says so and can be retried', async ({ page }) => {
  let fail = true;
  await page.route(/\/api\/annotations(\?.*)?$/, (route) => fail
    ? route.fulfill({ status: 500, json: { error: 'database_error' } })
    : route.fulfill({ json: { annotations: [], books: {}, devices: {}, totals_by_type: {}, orphaned_count: 0,
      colors: [], sources: [], has_unassigned: false, next_cursor: null } }));
  await page.goto('/app/annotations');
  await expect(page.getByText('Could not load highlights and notes.')).toBeVisible({ timeout: 20_000 });
  fail = false;
  await page.getByRole('button', { name: 'Try again' }).click();
  await expect(page.getByText(/^Nothing here yet/)).toBeVisible();
});
