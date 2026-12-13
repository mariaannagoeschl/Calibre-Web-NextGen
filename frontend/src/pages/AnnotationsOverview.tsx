import { useEffect, useMemo, useState, type ReactNode } from 'react';
import { Link, useLocation, useSearch } from 'wouter';
import { useInfiniteQuery } from '@tanstack/react-query';
import { BookOpen, Bookmark, Download, Highlighter, PenLine, Search } from 'lucide-react';
import { apiGet, apiUrl } from '../lib/api';
import { useMe } from '../lib/queries';
import { canReadBooks } from '../lib/permissions';
import { parseApiTimestamp } from '../lib/relativeTime';
import { annotationDeviceLabel, effectiveDevice } from '../lib/annotationDevices';
import { useIntersectionObserver } from '../lib/useIntersectionObserver';
import { useI18n, useT, type TFunction } from '../lib/i18n';
import { browserLocale } from '../lib/locale';
import {
  filterQuery, groupByBook, hasActiveFilter, originLabel, parseFilters, placeholderFor, readerHref,
  sourceLabel, type DisplayKind, type FilterKey, type OverviewAnnotation, type OverviewGroup,
  type OverviewPage,
} from '../lib/annotationsOverview';
import { SPA_ROUTES } from '../lib/routes';
import { BookCover } from '../components/BookCover';
import { EmptyState } from '../components/EmptyState';
import { SpinnerCentered } from '../components/Spinner';
import styles from './AnnotationsOverview.module.css';

const COLOR_HEX: Record<string, string> = {
  yellow: '#e6c34a', red: '#d9534f', green: '#5cb85c', blue: '#5b9bd5', pink: '#e8afcf', grey: '#a0a0a0',
};
const EXPORT_FORMATS = [['md', 'Markdown'], ['csv', 'CSV'], ['json', 'JSON']];
const KINDS: DisplayKind[] = ['highlight', 'highlight_with_note', 'note', 'dogear', 'markup', 'unknown'];
const SEARCH_DELAY_MS = 300;

const colorName = (color: string | null, t: TFunction) => {
  switch (color) {
    case 'yellow': return t('Yellow');
    case 'red': return t('Red');
    case 'green': return t('Green');
    case 'blue': return t('Blue');
    case 'pink': return t('Pink');
    case 'grey': return t('Grey');
    default: return color || t('Unknown color');
  }
};

const kindName = (kind: DisplayKind, t: TFunction) => {
  switch (kind) {
    case 'highlight': return t('Highlights');
    case 'highlight_with_note': return t('Highlights with a note');
    case 'note': return t('Notes');
    case 'dogear': return t('Dog-ears');
    case 'markup': return t('Handwritten markup');
    default: return t('Unknown type');
  }
};

const ImportLink = ({ children }: { children: ReactNode }) => (
  <a href={apiUrl('/annotations/import')}>{children}</a>
);

const Placeholder = ({ row }: { row: OverviewAnnotation }) => {
  const t = useT();
  const kind = placeholderFor(row);
  if (!kind) return null;
  return (
    <p className={styles.placeholder}>
      <PenLine size={15} aria-hidden="true" focusable={false} />
      {kind === 'markup' ? t('Handwritten markup, preview not available')
        : kind === 'empty' ? t('(no text captured)')
        : row.raw_type ? t('Unknown annotation type “{type}”, preview not available', { type: row.raw_type })
        : t('Annotation without readable content')}
    </p>
  );
};

const AnnotationRow = ({ row, group, devices, canRead }: {
  row: OverviewAnnotation; group: OverviewGroup; devices: OverviewPage['devices']; canRead: boolean;
}) => {
  const { t, locale } = useI18n();
  const href = readerHref(row, group.book, canRead);
  const instant = row.modified_at ? parseApiTimestamp(row.modified_at) : null;
  const isPassage = row.display_kind === 'highlight' || row.display_kind === 'highlight_with_note';
  return (
    <li className={styles.row} data-kind={row.display_kind}>
      {isPassage && (
        <span className={styles.bar} role="img" aria-label={colorName(row.highlight_color, t)}
          style={{ background: COLOR_HEX[row.highlight_color ?? ''] ?? 'var(--border-strong)' }} />
      )}
      <div className={styles.body}>
        <Placeholder row={row} />
        {row.display_kind === 'dogear' && (
          <p className={styles.placeholder}>
            <Bookmark size={15} aria-hidden="true" focusable={false} /> {t('Dog-eared page')}
          </p>
        )}
        {row.highlighted_text?.trim() && <blockquote>{row.highlighted_text}</blockquote>}
        {row.note_text?.trim() && <p className={styles.note}>{row.note_text}</p>}
        <p className={styles.meta}>
          <span>{annotationDeviceLabel(effectiveDevice(row), devices, t('Unknown device'), t('Deleted device'), t('Browser'))}</span>
          <span>{sourceLabel(row.source, t)}</span>
          {row.chapter_progress !== null && <span>{Math.round(row.chapter_progress * 100)}%</span>}
          {instant !== null && (
            <time dateTime={new Date(instant).toISOString()}>
              {new Date(instant).toLocaleDateString(browserLocale(locale), { dateStyle: 'medium' })}
            </time>
          )}
          {href && (
            <Link href={href} className={styles.open}>
              <BookOpen size={14} aria-hidden="true" focusable={false} /> {t('Open in reader')}
            </Link>
          )}
        </p>
      </div>
    </li>
  );
};

const BookGroup = ({ group, devices, canRead, startOpen }: {
  group: OverviewGroup; devices: OverviewPage['devices']; canRead: boolean; startOpen: boolean;
}) => {
  const t = useT();
  const [toggled, setToggled] = useState<boolean | null>(null);
  const open = toggled ?? startOpen;
  const { book, rows } = group;
  return (
    <li>
      <details className={styles.book} open={open} onToggle={(event) => setToggled(event.currentTarget.open)}>
        <summary>
          <span className={styles.cover} aria-hidden="true"><BookCover coverUrl={book.cover_url} title={book.title} /></span>
          <span className={styles.bookText}>
            <strong>{book.title || t('Book {id}', { id: book.id })}</strong>
            <small>
              {book.origins.map((origin) => `${originLabel(origin, t)}: ${origin.count}`).join(' · ')}
            </small>
          </span>
          <span className={styles.count}>{book.count}</span>
        </summary>
        {open && (
          <>
            <ul className={styles.rows} role="list">
              {rows.map((row) => (
                <AnnotationRow key={row.annotation_id} row={row} group={group} devices={devices} canRead={canRead} />
              ))}
            </ul>
            <p className={styles.bookFooter}>
              {rows.length < book.count && (
                <span>{t('Showing {shown} of {total} annotations.', { shown: rows.length, total: book.count })}</span>
              )}
              <Link href={`/book/${book.id}/annotations`}>{t('All highlights and notes of this book')}</Link>
            </p>
          </>
        )}
      </details>
    </li>
  );
};

const Filter = ({ label, value, options, onChange }: {
  label: string; value: string; options: { value: string; label: string }[]; onChange: (value: string) => void;
}) => (
  <label className={styles.filter}>
    <span>{label}</span>
    <select value={value} onChange={(event) => onChange(event.target.value)}>
      {options.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
    </select>
  </label>
);

export const AnnotationsOverview = () => {
  const t = useT();
  const me = useMe().data;
  const search = useSearch();
  const [, navigate] = useLocation();
  const filters = useMemo(() => parseFilters(search), [search]);
  const query = filterQuery(filters);
  const [draft, setDraft] = useState(filters.q ?? '');
  const overview = useInfiniteQuery({
    queryKey: ['annotations-overview', query],
    initialPageParam: '',
    queryFn: ({ pageParam, signal }): Promise<OverviewPage> => {
      const params = new URLSearchParams(query);
      if (pageParam) params.set('cursor', pageParam);
      const suffix = params.toString();
      return apiGet<OverviewPage>(`/api/annotations${suffix ? `?${suffix}` : ''}`, { signal });
    },
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    placeholderData: (previous) => previous,
  });

  const update = (key: FilterKey, value: string) => {
    const next = filterQuery({ ...parseFilters(search), [key]: value });
    navigate(`${SPA_ROUTES.annotationsOverview}${next ? `?${next}` : ''}`, { replace: true });
  };
  const clear = () => {
    setDraft('');
    navigate(SPA_ROUTES.annotationsOverview, { replace: true });
  };

  useEffect(() => {
    const applied = filters.q ?? '';
    setDraft((current) => (current.trim() === applied ? current : applied));
  }, [filters.q]);

  useEffect(() => {
    const text = draft.trim();
    if (text === (filters.q ?? '')) return undefined;
    const timer = setTimeout(() => update('q', text), SEARCH_DELAY_MS);
    return () => clearTimeout(timer);
  }, [draft, search]);

  const pages = overview.data?.pages;
  const first = pages?.[0];
  const groups = useMemo(() => groupByBook(pages ?? []), [pages]);
  const canLoadMore = overview.hasNextPage && !overview.isFetchingNextPage && !overview.isFetchNextPageError;
  const sentinel = useIntersectionObserver({ onIntersect: () => void overview.fetchNextPage(), enabled: canLoadMore });
  const active = hasActiveFilter(filters);
  const totals = first?.totals_by_type ?? {};
  const shown = filters.type
    ? totals[filters.type as DisplayKind] ?? 0
    : Object.values(totals).reduce((sum, count) => sum + count, 0);
  const devices = first?.devices ?? {};
  const all = { value: '', label: t('All') };

  return (
    <main className={styles.container}>
      <header className={styles.header}>
        <Highlighter size={22} aria-hidden="true" focusable={false} />
        <h1>{t('Highlights and notes')}</h1>
      </header>
      <p className={styles.hint}>
        {t('This page shows what this server holds, which can be less than what is on your devices. A Kobo only uploads annotations that changed since its last sync.')}{' '}
        <ImportLink>{t('Import KoboReader.sqlite for a full copy')}</ImportLink>
      </p>
      <search className={styles.filters}>
        <label className={`${styles.filter} ${styles.searchField}`}>
          <span>{t('Search')}</span>
          <span className={styles.searchInput}>
            <Search size={16} aria-hidden="true" focusable={false} />
            <input type="search" value={draft} maxLength={200} onChange={(event) => setDraft(event.target.value)} />
          </span>
        </label>
        <Filter label={t('Type')} value={filters.type ?? ''} onChange={(value) => update('type', value)} options={[all,
          ...KINDS.filter((kind) => first?.totals_by_type[kind] || filters.type === kind)
            .map((kind) => ({ value: kind, label: `${kindName(kind, t)} (${first?.totals_by_type[kind] ?? 0})` }))]} />
        <Filter label={t('Device')} value={filters.device ?? ''} onChange={(value) => update('device', value)} options={[all,
          ...Object.keys(devices).map((id) => ({ value: id, label: annotationDeviceLabel(id, devices, t('Unknown device'), t('Deleted device'), t('Browser')) })),
          ...(first?.has_unassigned || filters.device === 'unknown' ? [{ value: 'unknown', label: t('Unknown device') }] : [])]} />
        <Filter label={t('Color')} value={filters.color ?? ''} onChange={(value) => update('color', value)} options={[all,
          ...(first?.colors ?? []).map((color) => ({ value: color, label: colorName(color, t) }))]} />
        <Filter label={t('Source')} value={filters.source ?? ''} onChange={(value) => update('source', value)} options={[all,
          ...(first?.sources ?? []).map((source) => ({ value: source, label: sourceLabel(source, t) }))]} />
        <Filter label={t('Sort by')} value={filters.sort ?? 'title'} onChange={(value) => update('sort', value === 'title' ? '' : value)}
          options={[{ value: 'title', label: t('Title') }, { value: 'modified', label: t('Last modified') }]} />
      </search>
      {overview.isLoading ? <SpinnerCentered size={40} />
        : overview.isError && !first ? (
          <div role="alert">
            <EmptyState message={t('Could not load highlights and notes.')}>
              <button type="button" className={styles.button} onClick={() => void overview.refetch()}>{t('Try again')}</button>
              {active && <button type="button" className={styles.button} onClick={clear}>{t('Clear filters')}</button>}
            </EmptyState>
          </div>
        ) : (
          <>
            <div className={styles.toolbar}>
              <p role="status">{t('{n} annotations', { n: shown })}</p>
              {shown > 0 && (
                <details className={styles.export}>
                  <summary><Download size={14} aria-hidden="true" focusable={false} /> {t('Export')}</summary>
                  <div>
                    {EXPORT_FORMATS.map(([extension, name]) => (
                      <a key={extension} download href={apiUrl(`/api/annotations/export.${extension}${query ? `?${query}` : ''}`)}>{name}</a>
                    ))}
                  </div>
                </details>
              )}
            </div>
            {!!first?.orphaned_count && (
              <p className={styles.hint}>
                {t('Not listed: {n} annotations of books that are no longer in the library.', { n: first.orphaned_count })}
              </p>
            )}
            {groups.length > 0 ? (
              <ul className={styles.books} role="list" aria-busy={overview.isPlaceholderData}>
                {groups.map((group) => (
                  <BookGroup key={`${query}:${group.book.id}`} group={group} devices={devices}
                    canRead={canReadBooks(me)} startOpen={!!filters.q || groups.length === 1} />
                ))}
              </ul>
            ) : active ? (
              <EmptyState icon={Highlighter} message={t('No annotation matches these filters.')}>
                <button type="button" className={styles.button} onClick={clear}>{t('Clear filters')}</button>
              </EmptyState>
            ) : (
              <EmptyState icon={Highlighter} message={t('Nothing here yet. Highlight or write a note while reading, or import from a Kobo device.')}>
                <ImportLink>{t('Import KoboReader.sqlite for a full copy')}</ImportLink>
              </EmptyState>
            )}
            {overview.hasNextPage && (
              <div ref={sentinel} className={styles.more}>
                <button type="button" className={styles.button} disabled={overview.isFetchingNextPage}
                  onClick={() => void overview.fetchNextPage()}>
                  {overview.isFetchNextPageError ? t('Try again') : t('Load more')}
                </button>
              </div>
            )}
          </>
        )}
    </main>
  );
};
