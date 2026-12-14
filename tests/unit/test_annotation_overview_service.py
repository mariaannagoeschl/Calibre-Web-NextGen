# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later

from datetime import datetime, timedelta

import pytest

from tests.unit.annotation_overview_world import (  # noqa: F401
    add, device, library, session, user,
)


pytestmark = pytest.mark.unit


@pytest.fixture
def overview(session, library, user):
    from cps.services.annotation_overview import OverviewFilters, query_overview

    def _overview(*, sort="title", cursor=None, limit=50, **filters):
        return query_overview(
            user=user, session=session, library=library,
            filters=OverviewFilters(**filters), sort=sort, cursor=cursor,
            limit=limit,
        )

    return _overview


def _ids(page):
    return [row.annotation.annotation_id for row in page.rows]


def test_lists_annotations_of_every_book_in_title_then_reading_order(add, overview):
    add("cinder-late", book_id=1, chapter_progress=0.9)
    add("cinder-unplaced", book_id=1, chapter_progress=None)
    add("cinder-early", book_id=1, chapter_progress=0.1)
    add("anchor", book_id=4)
    add("beacon", book_id=3)

    page = overview()

    assert _ids(page) == [
        "anchor", "beacon", "cinder-early", "cinder-late", "cinder-unplaced",
    ]
    assert page.next_cursor is None


def test_hidden_rows_and_other_users_rows_are_excluded(add, overview):
    add("live")
    add("unset", hidden=None)
    add("deleted", hidden=True)
    add("foreign", user_id=8)

    page = overview()

    assert sorted(_ids(page)) == ["live", "unset"]
    assert page.totals_by_type == {"highlight": 2}


def test_books_the_user_may_not_see_leak_neither_rows_nor_counts(
        session, library, add, overview, user):
    from cps import db, ub

    tag = db.Tags("secret")
    library.session.add(tag)
    book = library.session.query(db.Books).filter(db.Books.id == 1).one()
    book.tags.append(tag)
    library.session.commit()
    user.denied_tags = "secret"
    session.add(ub.UserHiddenBook(user_id=7, book_id=3))
    session.commit()
    add("denied", book_id=1)
    add("hidden-book", book_id=3)
    add("visible", book_id=4)

    page = overview()

    assert _ids(page) == ["visible"]
    assert set(page.books) == {4}
    assert page.totals_by_type == {"highlight": 1}
    assert page.orphaned_count == 0


def test_books_removed_from_a_personal_library_stay_listed(session, add, overview, user):
    user.has_own_library = True
    session.commit()
    add("kept", book_id=1)

    assert _ids(overview()) == ["kept"]


def test_archived_books_are_left_out_without_counting_as_orphaned(session, add, overview):
    from cps import ub

    session.add_all([
        ub.ArchivedBook(user_id=7, book_id=1, is_archived=True),
        ub.ArchivedBook(user_id=7, book_id=2, is_archived=False),
        ub.ArchivedBook(user_id=8, book_id=3, is_archived=True),
    ])
    session.commit()
    add("archived", book_id=1, source="koreader", highlight_color="red")
    add("restored", book_id=2)
    add("archived-by-someone-else", book_id=3)

    page = overview()

    assert sorted(_ids(page)) == ["archived-by-someone-else", "restored"]
    assert set(page.books) == {2, 3}
    assert page.totals_by_type == {"highlight": 2}
    assert page.sources == {"kobo"}
    assert page.orphaned_count == 0


def test_rows_of_deleted_books_are_counted_as_orphaned(add, overview):
    add("live", book_id=1)
    add("gone-1", book_id=404)
    add("gone-2", book_id=405)
    add("gone-hidden", book_id=405, hidden=True)

    page = overview()

    assert _ids(page) == ["live"]
    assert page.orphaned_count == 2


@pytest.mark.parametrize("raw_type, text, note, expected", [
    ("highlight", "passage", None, "highlight"),
    ("highlight", "passage", " \n", "highlight"),
    ("highlight", "passage", "thought", "highlight_with_note"),
    ("note", "passage", "thought", "highlight_with_note"),
    ("note", None, "thought", "note"),
    ("annotation", "", "thought", "note"),
    ("dogear", None, None, "dogear"),
    ("Dog-Ear", None, None, "dogear"),
    ("markup", None, None, "markup"),
    ("sticker", None, None, "unknown"),
    ("sticker", "passage", None, "unknown"),
    (None, "passage", None, "highlight"),
    (None, "passage", "thought", "highlight_with_note"),
    (None, None, "thought", "note"),
    (None, None, None, "unknown"),
])
def test_display_kind(add, overview, raw_type, text, note, expected):
    add("row", annotation_type=raw_type, highlighted_text=text, note_text=note)

    page = overview()

    assert [(row.display_kind, row.raw_type) for row in page.rows] == [
        (expected, raw_type),
    ]
    assert page.totals_by_type == {expected: 1}
    assert _ids(overview(kind=expected)) == ["row"]


def test_materialization_evidence_is_exposed(session, add, overview):
    from cps import ub

    row = add("stylus", annotation_type="markup", highlighted_text=None)
    add("plain", chapter_progress=0.5)
    session.add(ub.KoboAnnotationMaterialization(
        annotation_id=row.id, raw_annotation_json=b"{}", raw_location_json=b"{}",
        raw_client_modified_utc="2026-12-01T00:00:00Z", payload_sha256="0" * 64,
        provenance="kobo_patch", attachments_state="nonempty",
    ))
    session.commit()

    page = overview()

    assert {
        item.annotation.annotation_id: (item.provenance, item.attachments_state)
        for item in page.rows
    } == {"stylus": ("kobo_patch", "nonempty"), "plain": (None, None)}
    assert page.books[1].origins == {
        ("kobo", None): 1, ("kobo", "kobo_patch"): 1,
    }


def test_filters_narrow_rows_and_book_counts(device, add, overview):
    clara, libra = device("Clara"), device("Libra")
    add("origin", origin_device_id=clara.id, highlight_color="#F6F3B3")
    add("reassigned", origin_device_id=clara.id, assigned_device_id=libra.id,
        highlight_color="yellow")
    add("web", source="webreader", highlight_color="#B2E1E8", book_id=4)

    assert sorted(_ids(overview(device_id=clara.id))) == ["origin"]
    assert sorted(_ids(overview(device_id=libra.id))) == ["reassigned"]
    assert _ids(overview(device_id=0)) == ["web"]
    assert sorted(_ids(overview(color="yellow"))) == ["origin", "reassigned"]
    assert _ids(overview(source="webreader")) == ["web"]
    assert _ids(overview(book_id=4)) == ["web"]
    page = overview(color="yellow", device_id=clara.id)
    assert page.books[1].count == 1
    assert page.device_ids == {clara.id, libra.id}
    assert page.has_unassigned is True
    assert page.colors == {"yellow", "blue"}
    assert page.sources == {"kobo", "webreader"}


def test_text_search_folds_umlauts_and_treats_wildcards_literally(add, overview):
    add("passage", highlighted_text="Die ÄSTHETIK des Widerstands")
    add("note", note_text="über 100% sicher")
    add("other", highlighted_text="100 Jahre")
    add("title", book_id=2, highlighted_text="nichts")

    assert _ids(overview(text="ästhetik")) == ["passage"]
    assert _ids(overview(text="100%")) == ["note"]
    assert _ids(overview(text="ÄTHER")) == ["title"]


def test_type_totals_ignore_the_type_filter_but_honour_the_others(add, overview):
    add("a")
    add("b", annotation_type="dogear", highlighted_text=None)
    add("c", book_id=4)

    assert overview(kind="dogear").totals_by_type == {"highlight": 2, "dogear": 1}
    assert overview(book_id=4).totals_by_type == {"highlight": 1}


def _walk(overview, **kwargs):
    seen, cursor = [], None
    while True:
        page = overview(cursor=cursor, **kwargs)
        seen.extend(_ids(page))
        cursor = page.next_cursor
        if cursor is None:
            return seen


@pytest.mark.parametrize("sort", ["title", "modified"])
def test_pages_cover_every_row_once(add, overview, sort):
    clock = datetime(2026, 12, 1, 12, 0, 0)
    for index in range(17):
        add(f"a-{index}", book_id=(index % 4) + 1,
            chapter_progress=None if index % 5 == 0 else (index % 3) / 3,
            client_modified_at=clock + timedelta(seconds=index % 4),
            created_at=clock)

    paged = _walk(overview, sort=sort, limit=3)

    assert paged == _ids(overview(sort=sort))
    assert len(set(paged)) == 17


def test_an_edit_on_the_server_counts_as_the_last_change(add, overview):
    clock = datetime(2026, 3, 1, 12, 0)
    add("imported", client_modified_at=clock, content_revision=1,
        server_modified_at=clock + timedelta(days=90))
    add("edited", client_modified_at=clock, content_revision=2,
        server_modified_at=clock + timedelta(days=60))

    page = overview(sort="modified")

    assert [(row.annotation.annotation_id, row.modified_at) for row in page.rows] == [
        ("edited", clock + timedelta(days=60)), ("imported", clock),
    ]


def test_devices_offered_as_filters_are_the_ones_that_match(device, add, overview):
    clara, libra = device("Clara"), device("Libra")
    add("reassigned", origin_device_id=clara.id, assigned_device_id=libra.id)

    page = overview()

    assert page.filter_device_ids == {libra.id}
    assert page.device_ids == {clara.id, libra.id}


def test_modified_sort_is_newest_first_with_a_clock_fallback(add, overview):
    clock = datetime(2026, 12, 1)
    add("device-clock", client_modified_at=clock + timedelta(days=2),
        created_at=clock)
    add("server-clock", server_modified_at=clock + timedelta(days=3),
        created_at=clock)
    add("created-only", created_at=clock + timedelta(days=1))

    page = overview(sort="modified")

    assert _ids(page) == ["server-clock", "device-clock", "created-only"]
    assert page.rows[0].modified_at == clock + timedelta(days=3)


@pytest.mark.parametrize("sort", ["title", "modified"])
def test_rows_added_or_removed_between_pages_never_repeat_or_skip_others(
        session, add, overview, sort):
    clock = datetime(2026, 12, 1)
    rows = [
        add(f"a-{index}", chapter_progress=index / 10,
            client_modified_at=clock - timedelta(hours=index))
        for index in range(6)
    ]
    first = overview(sort=sort, limit=3)
    assert _ids(first) == ["a-0", "a-1", "a-2"]

    add("inserted", chapter_progress=0.0,
        client_modified_at=clock + timedelta(hours=1))
    session.delete(rows[2])
    session.commit()

    second = overview(sort=sort, limit=3, cursor=first.next_cursor)
    assert _ids(second) == ["a-3", "a-4", "a-5"]


def test_title_cursor_survives_its_book_disappearing(library, add, overview):
    from cps import db

    add("anchor", book_id=4)
    add("beacon", book_id=3)
    add("cinder", book_id=1)
    first = overview(limit=2)
    assert _ids(first) == ["anchor", "beacon"]

    library.session.query(db.Books).filter(db.Books.id == 3).delete()
    library.session.commit()

    assert _ids(overview(limit=2, cursor=first.next_cursor)) == ["cinder"]


@pytest.mark.parametrize("cursor", [
    "", "%%%", "bm90LWpzb24", "W10", "eyJzb3J0IjoidGl0bGUifQ",
])
def test_malformed_cursor_is_rejected(add, overview, cursor):
    from cps.services.annotation_overview import InvalidCursor

    add("row")
    with pytest.raises(InvalidCursor):
        overview(cursor=cursor)


def test_cursor_with_an_unstorable_row_id_is_rejected(add, overview):
    from base64 import urlsafe_b64encode
    from cps.services.annotation_overview import InvalidCursor

    add("row")
    raw = b'{"sort":"modified","modified":null,"id":99999999999999999999}'
    with pytest.raises(InvalidCursor):
        overview(sort="modified", cursor=urlsafe_b64encode(raw).decode())


def test_cursor_of_another_sort_is_rejected(add, overview):
    from cps.services.annotation_overview import InvalidCursor

    add("a")
    add("b")
    cursor = overview(sort="title", limit=1).next_cursor
    with pytest.raises(InvalidCursor):
        overview(sort="modified", cursor=cursor)


def test_user_without_annotations_gets_an_empty_page(overview):
    page = overview()

    assert page.rows == []
    assert page.books == {}
    assert page.totals_by_type == {}
    assert page.orphaned_count == 0
    assert page.next_cursor is None
