# Calibre-Web Automated – fork of Calibre-Web
# Copyright (C) 2018-2026 Calibre-Web contributors
# Copyright (C) 2024-2026 Calibre-Web Automated contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import annotations

import base64
import binascii
import json
from bisect import bisect_left
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import and_, case, false, func, or_, select

from .. import db, ub
from .annotation_colors import to_display_name
from .annotation_types import to_storage_type

DISPLAY_KINDS = (
    "highlight", "highlight_with_note", "note", "dogear", "markup", "unknown",
)
SORTS = ("title", "modified")
NO_DEVICE = 0
NO_SOURCE = "unknown"

_BLANKS = " \t\r\n"


class InvalidCursor(ValueError):
    field = "cursor"


@dataclass(frozen=True)
class OverviewFilters:
    book_id: Optional[int] = None
    device_id: Optional[int] = None
    kind: Optional[str] = None
    color: Optional[str] = None
    source: Optional[str] = None
    text: Optional[str] = None


@dataclass(frozen=True)
class OverviewRow:
    annotation: Any
    display_kind: str
    raw_type: Optional[str]
    provenance: Optional[str]
    attachments_state: Optional[str]
    modified_at: Optional[datetime]


@dataclass(frozen=True)
class OverviewBook:
    id: int
    title: str
    count: int
    origins: dict


@dataclass(frozen=True)
class OverviewPage:
    rows: list
    next_cursor: Optional[str]
    totals_by_type: dict
    orphaned_count: int
    books: dict
    device_ids: frozenset
    filter_device_ids: frozenset
    has_unassigned: bool
    colors: frozenset
    sources: frozenset


def display_kind(raw_type, *, has_text, has_note):
    kind = to_storage_type(raw_type)
    if kind in ("markup", "dogear"):
        return kind
    if kind not in (None, "highlight", "note"):
        return "unknown"
    if kind == "highlight" or has_text:
        return "highlight_with_note" if has_note else "highlight"
    if kind == "note" or has_note:
        return "note"
    return "unknown"


def _is_filled(column):
    return case((func.trim(func.coalesce(column, ""), _BLANKS) != "", 1), else_=0)


_HAS_TEXT = _is_filled(ub.Annotation.highlighted_text)
_HAS_NOTE = _is_filled(ub.Annotation.note_text)
_CHANGED_SINCE_ARRIVAL = func.coalesce(ub.Annotation.content_revision, 1) > 1
_MODIFIED_AT = func.coalesce(
    case((_CHANGED_SINCE_ARRIVAL, ub.Annotation.server_modified_at)),
    ub.Annotation.client_modified_at,
    ub.Annotation.server_modified_at,
    ub.Annotation.created_at,
)
_EFFECTIVE_DEVICE = func.coalesce(
    ub.Annotation.assigned_device_id, ub.Annotation.origin_device_id,
)


def in_values(column, values):
    items = func.json_each(json.dumps(sorted(values))).table_valued("value").alias()
    return column.in_(select(items.c.value))


def live_annotations(session, user_id):
    return session.query(ub.Annotation).filter(
        ub.Annotation.user_id == user_id,
        or_(ub.Annotation.hidden.is_(None), ub.Annotation.hidden.is_(False)),
    )


def _resolve_books(library, user, candidates):
    if not candidates:
        return [], set()
    library.ensure_session()
    in_candidates = in_values(db.Books.id, candidates)
    existing = {
        book_id for (book_id,) in library.session.query(db.Books.id).filter(in_candidates)
    }
    visible = library.session.query(
        db.Books.id, db.Books.title, db.Books.sort,
    ).filter(in_candidates, library.common_filters(
        allow_show_global=True, user=user,
    )).all()
    ranked = sorted(
        ((sort or title or "").casefold(), book_id, title or "")
        for book_id, title, sort in visible
    )
    return ranked, existing


def _text_matches(query, text, ranked):
    needle = text.casefold()
    titles = {book_id for _key, book_id, title in ranked if needle in title.casefold()}
    return {
        row_id for row_id, book_id, passage, note in query.with_entities(
            ub.Annotation.id, ub.Annotation.book_id,
            ub.Annotation.highlighted_text, ub.Annotation.note_text,
        )
        if book_id in titles
        or needle in (passage or "").casefold()
        or needle in (note or "").casefold()
    }


def _apply_filters(query, filters, ranked, stored_colors):
    if filters.book_id is not None:
        query = query.filter(ub.Annotation.book_id == filters.book_id)
    if filters.device_id is not None:
        query = query.filter(
            _EFFECTIVE_DEVICE == (None if filters.device_id == NO_DEVICE else filters.device_id),
        )
    if filters.source is not None:
        query = query.filter(
            ub.Annotation.source == (None if filters.source == NO_SOURCE else filters.source),
        )
    if filters.color is not None:
        wanted = to_display_name(filters.color)
        query = query.filter(in_values(ub.Annotation.highlight_color, {
            color for color in stored_colors
            if color is not None and to_display_name(color) == wanted
        }))
    if filters.text:
        unindexed_id = ub.Annotation.id + 0
        query = query.filter(in_values(
            unindexed_id, _text_matches(query, filters.text, ranked),
        ))
    return query


def _encode_cursor(payload):
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _is_integer(value):
    return isinstance(value, int) and not isinstance(value, bool) and abs(value) < 1 << 63


def _decode_cursor(cursor, sort):
    try:
        raw = base64.b64decode(
            cursor + "=" * (-len(cursor) % 4), altchars=b"-_", validate=True,
        )
        payload = json.loads(raw)
    except (binascii.Error, UnicodeError, ValueError, RecursionError) as error:
        raise InvalidCursor("cursor is not decodable") from error
    if (not isinstance(payload, dict) or payload.get("sort") != sort
            or not _is_integer(payload.get("id"))):
        raise InvalidCursor("cursor does not belong to this listing")
    if sort == "modified":
        modified = payload.get("modified")
        try:
            payload["modified"] = None if modified is None else datetime.fromisoformat(modified)
        except (TypeError, ValueError) as error:
            raise InvalidCursor("cursor carries no usable date") from error
        return payload
    progress = payload.get("progress")
    if (not isinstance(payload.get("key"), str) or not _is_integer(payload.get("book"))
            or not (progress is None or _is_integer(progress) or isinstance(progress, float))):
        raise InvalidCursor("cursor carries no usable position")
    return payload


def _after_modified(cursor):
    same = and_(_MODIFIED_AT == cursor["modified"], ub.Annotation.id < cursor["id"])
    if cursor["modified"] is None:
        return same
    return or_(_MODIFIED_AT < cursor["modified"], _MODIFIED_AT.is_(None), same)


def _after_title(cursor, rank, ranked):
    target = (cursor["key"], cursor["book"])
    position = bisect_left(ranked, target)
    if position == len(ranked) or ranked[position][:2] != target:
        return rank >= position
    progress = ub.Annotation.chapter_progress
    same = and_(progress == cursor["progress"], ub.Annotation.id > cursor["id"])
    if cursor["progress"] is not None:
        same = or_(progress > cursor["progress"], progress.is_(None), same)
    return or_(rank > position, and_(rank == position, same))


def _order(query, sort, cursor, ranked):
    if sort == "modified":
        if cursor is not None:
            query = query.filter(_after_modified(cursor))
        return query.order_by(_MODIFIED_AT.desc().nullslast(), ub.Annotation.id.desc())
    ranks = func.json_each(
        json.dumps([book_id for _key, book_id, _title in ranked]),
    ).table_valued("key", "value").alias()
    query = query.join(ranks, ranks.c.value == ub.Annotation.book_id)
    if cursor is not None:
        query = query.filter(_after_title(cursor, ranks.c.key, ranked))
    return query.order_by(
        ranks.c.key,
        ub.Annotation.chapter_progress.asc().nullslast(),
        ub.Annotation.id.asc(),
    )


def _cursor_after(row, sort, ranked):
    annotation = row.annotation
    if sort == "modified":
        return _encode_cursor({
            "sort": sort, "id": annotation.id,
            "modified": row.modified_at.isoformat() if row.modified_at else None,
        })
    key = next(key for key, book_id, _title in ranked if book_id == annotation.book_id)
    return _encode_cursor({
        "sort": sort, "id": annotation.id, "key": key,
        "book": annotation.book_id, "progress": annotation.chapter_progress,
    })


def _with_materialization(query):
    return query.outerjoin(
        ub.KoboAnnotationMaterialization,
        ub.KoboAnnotationMaterialization.annotation_id == ub.Annotation.id,
    )


def _summarize_books(query, rows, ranked):
    on_page = {row.annotation.book_id for row in rows}
    origins = {book_id: {} for book_id in on_page}
    grouped = _with_materialization(
        query.filter(in_values(ub.Annotation.book_id, on_page)),
    ).with_entities(
        ub.Annotation.book_id, ub.Annotation.source,
        ub.KoboAnnotationMaterialization.provenance, func.count(ub.Annotation.id),
    ).group_by(
        ub.Annotation.book_id, ub.Annotation.source,
        ub.KoboAnnotationMaterialization.provenance,
    )
    for book_id, source, provenance, count in grouped:
        origins[book_id][(source, provenance)] = count
    return {
        book_id: OverviewBook(
            id=book_id, title=title, count=sum(origins[book_id].values()),
            origins=origins[book_id],
        )
        for _key, book_id, title in ranked if book_id in on_page
    }


def query_overview(*, user, session, library, filters=OverviewFilters(),
                   sort="title", cursor=None, limit=None):
    if sort not in SORTS:
        raise ValueError(f"unknown sort: {sort!r}")
    after = None if cursor is None else _decode_cursor(cursor, sort)
    live = live_annotations(session, int(user.id))
    per_book = dict(live.with_entities(
        ub.Annotation.book_id, func.count(ub.Annotation.id),
    ).group_by(ub.Annotation.book_id).all())
    ranked, existing = _resolve_books(library, user, per_book)
    in_scope = live.filter(in_values(
        ub.Annotation.book_id, {book_id for _key, book_id, _title in ranked},
    ))
    facets = in_scope.with_entities(
        ub.Annotation.origin_device_id, ub.Annotation.assigned_device_id,
        ub.Annotation.highlight_color, ub.Annotation.source,
    ).distinct().all()

    query = _apply_filters(
        in_scope, filters, ranked,
        {color for _origin, _assigned, color, _source in facets},
    )
    totals = Counter()
    wanted_shapes = []
    for raw_type, has_text, has_note, count in query.with_entities(
            ub.Annotation.annotation_type, _HAS_TEXT, _HAS_NOTE,
            func.count(ub.Annotation.id),
    ).group_by(ub.Annotation.annotation_type, _HAS_TEXT, _HAS_NOTE):
        kind = display_kind(raw_type, has_text=has_text, has_note=has_note)
        totals[kind] += count
        if kind == filters.kind:
            wanted_shapes.append(and_(
                ub.Annotation.annotation_type == raw_type,
                _HAS_TEXT == has_text, _HAS_NOTE == has_note,
            ))
    if filters.kind is not None:
        query = query.filter(or_(false(), *wanted_shapes))

    listing = _order(_with_materialization(query), sort, after, ranked).with_entities(
        ub.Annotation, _HAS_TEXT, _HAS_NOTE, _MODIFIED_AT,
        ub.KoboAnnotationMaterialization.provenance,
        ub.KoboAnnotationMaterialization.attachments_state,
    )
    if limit is not None:
        listing = listing.limit(limit + 1)
    rows = [
        OverviewRow(
            annotation=annotation,
            display_kind=display_kind(
                annotation.annotation_type, has_text=has_text, has_note=has_note,
            ),
            raw_type=annotation.annotation_type,
            provenance=provenance,
            attachments_state=attachments_state,
            modified_at=modified_at,
        )
        for annotation, has_text, has_note, modified_at, provenance, attachments_state
        in listing
    ]
    next_cursor = None
    if limit is not None and len(rows) > limit:
        rows = rows[:limit]
        next_cursor = _cursor_after(rows[-1], sort, ranked)
    return OverviewPage(
        rows=rows,
        next_cursor=next_cursor,
        totals_by_type=dict(totals),
        orphaned_count=sum(
            count for book_id, count in per_book.items() if book_id not in existing
        ),
        books=_summarize_books(query, rows, ranked),
        device_ids=frozenset(
            device_id for origin, assigned, _color, _source in facets
            for device_id in (origin, assigned) if device_id is not None
        ),
        filter_device_ids=frozenset(
            assigned or origin for origin, assigned, _color, _source in facets
        ) - {None},
        has_unassigned=any(
            origin is None and assigned is None
            for origin, assigned, _color, _source in facets
        ),
        colors=frozenset(
            to_display_name(color) for _origin, _assigned, color, _source in facets
        ) - {None},
        sources=frozenset(
            source or NO_SOURCE for _origin, _assigned, _color, source in facets
        ),
    )
