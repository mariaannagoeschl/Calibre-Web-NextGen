import { sourceLabel } from './annotationLabels.ts';
import type { TFunction } from './i18n';
import { getPrimaryReadTarget, getReadTargets } from './readerTarget.ts';

export const DISPLAY_KINDS = ['highlight', 'highlight_with_note', 'note', 'dogear', 'markup', 'unknown'] as const;
export type DisplayKind = typeof DISPLAY_KINDS[number];

export interface OverviewAnnotation {
  annotation_id: string;
  book_id: number;
  display_kind: DisplayKind;
  raw_type: string | null;
  highlighted_text: string | null;
  note_text: string | null;
  highlight_color: string | null;
  chapter_progress: number | null;
  position_type: string | null;
  source: string | null;
  provenance: string | null;
  attachments_state: string | null;
  origin_device_id: string | null;
  assigned_device_id: string | null;
  created_at: string | null;
  modified_at: string | null;
}

export interface OverviewOrigin { source: string | null; provenance: string | null; count: number }

export interface OverviewBook {
  id: number;
  title: string;
  cover_url: string | null;
  formats: string[];
  count: number;
  origins: OverviewOrigin[];
}

export interface OverviewPage {
  annotations: OverviewAnnotation[];
  books: Record<string, OverviewBook>;
  devices: Record<string, { label: string; model: string | null; type: string }>;
  filter_devices: string[];
  totals_by_type: Partial<Record<DisplayKind, number>>;
  orphaned_count: number;
  colors: string[];
  sources: string[];
  has_unassigned: boolean;
  next_cursor: string | null;
}

export interface OverviewGroup { book: OverviewBook; rows: OverviewAnnotation[] }

const FILTER_KEYS = ['device', 'type', 'color', 'source', 'q', 'sort'] as const;
export type FilterKey = typeof FILTER_KEYS[number];
export type OverviewFilters = Partial<Record<FilterKey, string>>;

export const parseFilters = (search: string): OverviewFilters => {
  const params = new URLSearchParams(search);
  return Object.fromEntries(
    FILTER_KEYS.map((key) => [key, params.get(key)]).filter(([, value]) => value),
  );
};

export const filterQuery = (filters: OverviewFilters): string => {
  const params = new URLSearchParams();
  FILTER_KEYS.forEach((key) => {
    const value = filters[key];
    if (value) params.set(key, value);
  });
  const query = params.toString();
  return query && `?${query}`;
};

export const hasActiveFilter = (filters: OverviewFilters): boolean =>
  FILTER_KEYS.some((key) => key !== 'sort' && !!filters[key]);

export const groupByBook = (pages: OverviewPage[]): OverviewGroup[] => {
  const groups = new Map<number, OverviewGroup>();
  const seen = new Set<string>();
  pages.forEach((page) => page.annotations.forEach((row) => {
    const key = `${row.book_id}:${row.annotation_id}`;
    const book = page.books[String(row.book_id)];
    if (!book || seen.has(key)) return;
    seen.add(key);
    const group = groups.get(row.book_id) ?? { book, rows: [] };
    group.book = book;
    group.rows.push(row);
    groups.set(row.book_id, group);
  }));
  return [...groups.values()];
};

export const placeholderFor = (row: OverviewAnnotation): 'markup' | 'unknown' | 'dogear' | 'empty' | null => {
  if (row.display_kind === 'markup' || row.display_kind === 'unknown' || row.display_kind === 'dogear') return row.display_kind;
  return row.highlighted_text?.trim() || row.note_text?.trim() ? null : 'empty';
};

const FIXED_LAYOUT_FORMATS: Record<string, string[]> = {
  pdf_quad: ['pdf'],
  comic_page: ['cbz', 'cbr', 'cbt'],
};

export const readerHref = (
  row: OverviewAnnotation, book: OverviewBook, canRead: boolean,
): string | null => {
  if (row.position_type === 'unanchored') return null;
  const fixedLayout = FIXED_LAYOUT_FORMATS[row.position_type ?? ''];
  if (fixedLayout) {
    return getReadTargets(book.id, book.formats, canRead)
      .find((target) => fixedLayout.includes(target.format))?.href ?? null;
  }
  const target = getPrimaryReadTarget(book.id, book.formats, canRead);
  return target?.startsWith('/read/')
    ? `${target}?annotation=${encodeURIComponent(row.annotation_id)}`
    : target;
};

export const originLabel = (
  { source, provenance }: Pick<OverviewOrigin, 'source' | 'provenance'>, t: TFunction,
): string => {
  if (source !== 'kobo') return sourceLabel(source, t);
  switch (provenance) {
    case 'kobo_patch': return t('Kobo sync');
    case 'kobo_cloud_seed': return t('Copied from the Kobo cloud');
    case null: return t('Kobo import or earlier sync');
    default: return t('Kobo');
  }
};
