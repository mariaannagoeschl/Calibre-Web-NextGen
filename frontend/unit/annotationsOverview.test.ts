import assert from 'node:assert/strict';
import test from 'node:test';
import { COLOR_HEX } from '../src/lib/annotationLabels.ts';
import {
  filterQuery, groupByBook, hasActiveFilter, originLabel, parseFilters, placeholderFor, readerHref,
  type OverviewAnnotation, type OverviewBook, type OverviewPage,
} from '../src/lib/annotationsOverview.ts';

const row = (annotation_id: string, book_id: number, extra: Partial<OverviewAnnotation> = {}): OverviewAnnotation => ({
  annotation_id, book_id, display_kind: 'highlight', raw_type: 'highlight', highlighted_text: 'Passage',
  note_text: null, highlight_color: 'yellow', chapter_progress: 0.5, position_type: null, source: 'kobo',
  provenance: null, attachments_state: null, origin_device_id: null, assigned_device_id: null,
  created_at: null, modified_at: null, ...extra,
});
const book = (id: number, title: string, count: number): OverviewBook => ({
  id, title, count, cover_url: null, formats: ['EPUB'], origins: [{ source: 'kobo', provenance: null, count }],
});
const page = (annotations: OverviewAnnotation[], books: OverviewBook[]): OverviewPage => ({
  annotations, books: Object.fromEntries(books.map((item) => [String(item.id), item])), devices: {}, filter_devices: [],
  totals_by_type: {}, orphaned_count: 0, colors: [], sources: [], has_unassigned: false, next_cursor: null,
});

test('a book split across two pages stays one group and keeps the order it was first seen in', () => {
  const groups = groupByBook([
    page([row('a1', 2), row('b1', 1)], [book(2, 'Anchor', 3), book(1, 'Beacon', 1)]),
    page([row('a2', 2), row('a3', 2)], [book(2, 'Anchor', 3)]),
  ]);
  assert.deepEqual(groups.map((group) => [group.book.title, group.rows.map((item) => item.annotation_id)]), [
    ['Anchor', ['a1', 'a2', 'a3']],
    ['Beacon', ['b1']],
  ]);
  assert.equal(groups[0].book.count, 3);
});

test('a row served twice after a refetch is listed once', () => {
  const groups = groupByBook([
    page([row('a1', 2)], [book(2, 'Anchor', 1)]),
    page([row('a1', 2)], [book(2, 'Anchor', 1)]),
  ]);
  assert.equal(groups[0].rows.length, 1);
});

test('two books may hold the same annotation id', () => {
  const groups = groupByBook([page([row('same', 1), row('same', 2)], [book(1, 'One', 1), book(2, 'Two', 1)])]);
  assert.deepEqual(groups.map((group) => group.rows.length), [1, 1]);
});

test('rows without readable content get a placeholder and readable rows never do', () => {
  const blank = { highlighted_text: null, note_text: null };
  assert.equal(placeholderFor(row('a', 1, { display_kind: 'markup', raw_type: 'markup', ...blank })), 'markup');
  assert.equal(placeholderFor(row('a', 1, { display_kind: 'unknown', raw_type: 'sticker', ...blank })), 'unknown');
  assert.equal(placeholderFor(row('a', 1, { display_kind: 'unknown', raw_type: 'sticker' })), 'unknown');
  assert.equal(placeholderFor(row('a', 1, { highlighted_text: ' ' })), 'empty');
  assert.equal(placeholderFor(row('a', 1)), null);
  assert.equal(placeholderFor(row('a', 1, { display_kind: 'note', highlighted_text: null, note_text: 'Idea' })), null);
  assert.equal(placeholderFor(row('a', 1, { display_kind: 'dogear', ...blank })), 'dogear');
});

test('the reader link names the annotation and is withheld where no position exists', () => {
  const epub = book(7, 'Book', 1);
  assert.equal(readerHref(row('id/1', 7), epub, true), '/read/7?annotation=id%2F1');
  assert.equal(readerHref(row('id', 7), epub, false), null);
  assert.equal(readerHref(row('id', 7, { position_type: 'unanchored' }), epub, true), null);
  assert.equal(readerHref(row('id', 7), { ...epub, formats: [] }, true), null);
  assert.equal(readerHref(row('id', 7), { ...epub, formats: ['PDF'] }, true), '/view/7/pdf');
});

test('a PDF or comic annotation opens the format it was made in', () => {
  const both = { ...book(7, 'Book', 1), formats: ['EPUB', 'PDF', 'CBZ'] };
  assert.equal(readerHref(row('id', 7, { position_type: 'pdf_quad' }), both, true), '/view/7/pdf');
  assert.equal(readerHref(row('id', 7, { position_type: 'comic_page' }), both, true), '/view/7/cbz');
  assert.equal(readerHref(row('id', 7, { position_type: 'pdf_quad' }), { ...both, formats: ['EPUB'] }, true), null);
  assert.equal(readerHref(row('id', 7, { position_type: 'pdf_quad' }), both, false), null);
  assert.equal(readerHref(row('id', 7, { position_type: 'cfi' }), both, true), '/read/7?annotation=id');
});

test('every color of the Kobo palette and the web reader has a swatch', () => {
  assert.deepEqual(Object.keys(COLOR_HEX).sort(), ['blue', 'green', 'grey', 'pink', 'red', 'yellow']);
});

test('filters survive the URL round trip and foreign parameters are dropped', () => {
  const filters = parseFilters('type=markup&q=a%20b&device=unknown&sort=modified&evil=1');
  assert.deepEqual(filters, { type: 'markup', q: 'a b', device: 'unknown', sort: 'modified' });
  assert.equal(filterQuery(filters), '?device=unknown&type=markup&q=a+b&sort=modified');
  assert.equal(filterQuery({ ...filters, q: '', sort: '' }), '?device=unknown&type=markup');
  assert.equal(filterQuery({}), '');
});

test('sorting alone is not an active filter', () => {
  assert.equal(hasActiveFilter({ sort: 'modified' }), false);
  assert.equal(hasActiveFilter({ color: 'yellow' }), true);
});

test('each origin says how its rows arrived', () => {
  const label = (source: string | null, provenance: string | null) =>
    originLabel({ source, provenance }, (key) => key);
  assert.equal(label('kobo', 'kobo_patch'), 'Kobo sync');
  assert.equal(label('kobo', 'kobo_cloud_seed'), 'Copied from the Kobo cloud');
  assert.equal(label('kobo', null), 'Kobo import or earlier sync');
  assert.equal(label('kobo', 'cwng_authored'), 'Kobo');
  assert.equal(label('webreader', 'cwng_authored'), 'Web reader');
  assert.equal(label('koreader', null), 'KOReader');
  assert.equal(label(null, null), 'Unknown source');
});
