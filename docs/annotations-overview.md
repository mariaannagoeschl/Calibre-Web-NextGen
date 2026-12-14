# Highlights and notes overview

The overview lists every highlight, note and dog-ear the signed-in user has on this server, across all books. Open **Highlights and notes** from the sidebar or the account menu in the new UI, or go to `/app/annotations`.

## What it shows

- Annotations are grouped by book, with the cover, the title and the number of annotations that match the current filters. Expand a book to read them.
- Each annotation shows its passage, note, color, device, source, position and the date it was last changed. For an annotation that was never changed after it arrived, that is the date from the device.
- **Open in reader** opens an EPUB at the annotation. If the place cannot be found in the current file, the reader opens its list of highlights instead. PDF and comic annotations open the PDF or comic file without jumping to the place.
- The line under a book title says how its annotations reached the server:

| Label | Meaning |
|---|---|
| Kobo sync | A Kobo uploaded it during a sync |
| Copied from the Kobo cloud | Taken from your Kobo account when two-way sync was set up for the book |
| Kobo import or earlier sync | Imported from `KoboReader.sqlite`, or synced before the server recorded how |
| KOReader, Web reader, Reading app, CrossPoint | Created in that app |

You can filter by type, device, color and source, search passages, notes and book titles, and sort by title or by last change. The filters are part of the address, so a filtered view can be bookmarked.

The page is read-only. To edit, delete or reassign annotations, use the page of the book.

## Why annotations from a Kobo can be missing

The overview shows what the server holds, not everything on your devices. During a sync a Kobo only uploads annotations that changed since its last sync. Older highlights stay on the device until you change them.

To copy all of them:

1. Connect the Kobo to a computer with a USB cable.
2. Find `.kobo/KoboReader.sqlite` on the device. The `.kobo` folder is hidden.
3. Choose **Import KoboReader.sqlite for a full copy** on the overview page and upload the file.

## Handwritten markup

Kobo devices with a stylus store handwriting as a separate type, `markup`. The server cannot display it. The overview lists these entries as "Handwritten markup, preview not available", and exports mark them with `content not available`. Types the server does not know are treated the same way.

## Books that are not listed

Annotations are only listed for books you may see. Books you have hidden, and books your account is not allowed to see, are left out.

Archived books are left out too, both on the page and in exports. Their annotations stay stored and appear again when you take the book out of the archive. Until then you can read them on the page of the book. Deleting a book on a Kobo can archive it on the server, unless your account only syncs selected shelves.

If a book was deleted from the library, its annotations stay stored. The page shows how many there are, but not their text.

## Export

**Export** downloads every annotation that matches the current filters as Markdown, CSV or JSON. The CSV and JSON files have the same fields as the export of a single book, plus:

| Field | Content |
|---|---|
| `book_title` | Title of the book |
| `annotation_type` | Type as sent by the device, for example `highlight`, `dogear` or `markup` |
| `content_status` | `captured`, `no content` for a dog-ear, or `content not available` |
| `provenance` | `kobo_patch`, `kobo_cloud_seed`, `cwng_authored`, or empty |

## API

`GET /api/annotations` returns one page of annotations as JSON and needs a signed-in session. `GET /api/annotations/export.md`, `.csv` and `.json` return the exports.

| Parameter | Values |
|---|---|
| `book_id` | Number of a book |
| `device` | Public id of one of your devices, or `unknown` |
| `type` | `highlight`, `highlight_with_note`, `note`, `dogear`, `markup`, `unknown` |
| `color` | Color name, for example `yellow` |
| `source` | `kobo`, `koreader`, `webreader`, `textquote`, `crosspoint`, `unknown` |
| `q` | Search text, at most 200 characters |
| `sort` | `title` (default) or `modified` |
| `cursor` | `next_cursor` of the previous page, not used by the exports |

An invalid value is answered with status 400 and the name of the parameter in `field`.
