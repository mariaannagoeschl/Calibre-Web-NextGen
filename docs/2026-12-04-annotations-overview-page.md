# Plan: library-wide annotations overview page

Date: 2026-12-04

## Goal

One page that lists every annotation the current user holds across the whole library, with filters,
search and export. Today every annotation surface is per book: `/annotations/<book_id>`, its
`data.json`, the md/csv/json exports and the SPA page `frontend/src/pages/Annotations.tsx`.

## Constraints learned from issue #1666

Issue #1666 measured Kobo annotation sync on hardware (Clara BW 4.45.23792, Libra Colour backup).
Four of its findings shape this page:

1. **The server set is not the device set.** Nickel's `PATCH /api/v3/content/<id>/annotations`
   carries only annotations changed since the last exchange (a delta, not a snapshot). Measured
   capture ratios were 1/88 and 1/7 for books with older highlights. The overview must therefore not
   present itself as "all annotations on your devices". It shows what CWNG holds, and it should say
   per book where the rows came from (Kobo PATCH, Kobo cloud seed, `KoboReader.sqlite` import,
   KOReader, web reader) so gaps are explainable.
2. **Types beyond `highlight` and `dogear` exist in the fleet.** The Libra Colour backup held
   2964 `highlight`, 49 `markup` and 3 `note` rows. A Kobo `note` is a highlight plus `Annotation`
   text, so it must render as a highlight with a note, not as a bare highlight. A `markup` row
   (stylus) has empty `Text` and `Annotation`; its content lives in `ExtraAnnotationData`
   (UTF-16 structured blob) or, on the wire, presumably in `attachments` (assumed, not observed).
   The page must render rows of unknown or content-less types as an explicit placeholder
   ("Handwritten markup, preview not available"), never drop them and never show an empty card.
3. **`markup` cannot be round-tripped by the generic `annotation` model.** Because a served
   annotation GET replaces the device's whole `Bookmark` set for that book, any server-authored
   response that omits `markup` deletes the user's stylus annotations. The overview page is
   read-only by design; any bulk action added later (delete, reassign, recolour) must go through the
   existing per-book authority gates and must refuse books that contain a `markup` row or a
   materialization with `attachments_state = 'nonempty'`. Fail closed per book.
4. **`startPath` has no canonical encoding** (`span#kobo\.3\.4` and `content/….html#kobo.194.6`
   coexist). The page must not normalise location fields; it links to the reader using the existing
   per-book anchor resolution (`_resolve_annotation_anchor`) instead of deriving its own.

## Data available

- `ub.Annotation`: `user_id`, `book_id`, `annotation_type`, `highlighted_text`, `note_text`,
  `highlight_color`, `chapter_progress`, `source`, `origin_device_id`, `assigned_device_id`,
  `hidden`, `created_at`, `client_modified_at`.
- `ub.KoboAnnotationMaterialization`: `provenance` (`kobo_cloud_seed`, `kobo_patch`,
  `cwng_authored`) and `attachments_state` (`missing`, `empty`, `nonempty`, `invalid`). A
  `nonempty` state is the first observable signal of a stylus payload on the wire.

No schema change is needed for this plan.

## Steps

### Step 1: library-wide query service

- Add `cps/services/annotation_overview.py` with one query function taking `user_id`, filters
  (book, device, type, colour, source, text query), sort (book title, modified date) and cursor
  pagination.
- Exclude `hidden` rows, exactly like `_load_user_annotations`.
- Join against the Calibre DB with the user's visibility filters (`calibre_db.common_filters`) so
  books the user may not see never leak titles or text. Rows whose `book_id` no longer exists are
  reported in a separate "orphaned" count, not silently dropped.
- Outer join `KoboAnnotationMaterialization` to expose `provenance` and `attachments_state`.
- Per-row field `display_kind`: `highlight`, `highlight_with_note`, `note`, `dogear`, `markup`,
  `unknown`, derived from `annotation_type` via `to_storage_type` plus the presence of note text.
  Unknown tokens are kept verbatim in a `raw_type` field.
- Unit tests: visibility filter, hidden rows, orphaned books, `markup` and unknown types survive,
  pagination stability.

### Step 2: JSON endpoint

- `GET /api/annotations` in `cps/annotations.py` (blueprint `annotations_bp`),
  `@user_login_required`, returning `{annotations, next_cursor, totals_by_type, orphaned_count,
  devices}`.
- Reuse `_annotation_device_payload` for device labels.
- Strict, read-only. No write routes on this surface.
- Tests: auth required, user isolation, filter combinations, `markup` placeholder row present.

### Step 3: SPA page

- Add `SPA_ROUTES.annotationsOverview` and `frontend/src/pages/AnnotationsOverview.tsx`.
- Mobile-first list grouped by book (cover, title, count), expandable to the rows; each row shows
  passage, note, colour, device, source and date, and links to the reader position and to the
  existing per-book page.
- Placeholder card for `markup` and `unknown` types with the type name and date.
- Filter bar: device, type, colour, source, text search. Empty state explains that Kobo only uploads
  changed annotations and links to the `KoboReader.sqlite` import for a full copy.
- Navigation entry in the user menu.
- New strings through the existing SPA string extraction (`cps/spa_strings.py`).
- Unit tests for grouping and placeholder rendering; one e2e spec for load, filter and navigation.

### Step 4: library-wide export

- `GET /api/annotations/export.{md,csv,json}` reusing the per-book export builders, honouring the
  same filters.
- `markup` rows are exported with type and metadata and an explicit "content not available" marker,
  so an export never implies the stylus content was captured.

### Step 5: docs

- Document the page in `docs/` (what it shows, why it can be incomplete for Kobo, how to get a full
  copy via `KoboReader.sqlite` import).

## Out of scope

- Rendering handwritten `markup` content. That needs either `ExtraAnnotationData` plus the
  `.kobo/markups/` files from a `KoboReader.sqlite` import, or a wire capture with
  `attachments_state = 'nonempty'`. Tracked as a separate plan.
- Any write or bulk action from the overview page (see constraint 3).
