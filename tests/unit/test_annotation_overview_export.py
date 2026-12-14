# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later

import csv
import io

import pytest

from tests.unit.annotation_overview_world import (  # noqa: F401
    add, client, device, fetch, library, session, user,
)


pytestmark = pytest.mark.unit

MARKER = "content not available"


@pytest.fixture
def mixed(add):
    add("quote", book_id=4, highlighted_text="Call me Ishmael",
        note_text="opening", highlight_color="#F6F3B3", chapter_progress=0.1)
    add("stylus", book_id=4, annotation_type="markup", highlighted_text=None,
        chapter_progress=0.2)
    add("corner", book_id=3, annotation_type="dogear", highlighted_text=None)
    add("sticker", book_id=3, annotation_type="sticker", highlighted_text=None,
        chapter_progress=0.9)


def _csv(response):
    return list(csv.DictReader(io.StringIO(response.get_data(as_text=True))))


def test_csv_lists_every_book_and_marks_uncaptured_content(mixed, fetch):
    response = fetch("/export.csv")

    assert response.status_code == 200
    assert response.mimetype == "text/csv"
    assert response.headers["Content-Disposition"] == (
        'attachment; filename="highlights-and-notes.csv"'
    )
    rows = _csv(response)
    assert [
        (row["book_title"], row["annotation_id"], row["annotation_type"], row["content_status"])
        for row in rows
    ] == [
        ("Anchor", "quote", "highlight", "captured"),
        ("Anchor", "stylus", "markup", MARKER),
        ("Beacon", "sticker", "sticker", MARKER),
        ("Beacon", "corner", "dogear", "no content"),
    ]
    assert rows[0]["highlighted_text"] == "Call me Ishmael"
    assert rows[0]["highlight_color"] == "yellow"
    assert rows[1]["highlighted_text"] == ""


def test_an_unknown_type_is_marked_even_when_it_carries_text(add, fetch):
    add("sticker", annotation_type="sticker", highlighted_text="Partial")

    assert _csv(fetch("/export.csv"))[0]["content_status"] == MARKER
    body = fetch("/export.md").get_data(as_text=True)
    assert f"> [sticker: {MARKER}]" in body
    assert "> Partial" in body


def test_csv_keeps_the_per_book_columns(mixed, fetch):
    from cps.annotations import _EXPORT_FIELDS

    assert set(_EXPORT_FIELDS) <= set(_csv(fetch("/export.csv"))[0])


def test_json_groups_by_book(add, mixed, fetch):
    add("orphan", book_id=404)

    payload = fetch("/export.json").get_json()

    assert payload["schema_version"] == 1
    assert payload["user_id"] == 7
    assert payload["annotation_count"] == 4
    assert payload["orphaned_count"] == 1
    assert [
        (book["book_id"], book["book_title"], book["annotation_count"])
        for book in payload["books"]
    ] == [(4, "Anchor", 2), (3, "Beacon", 2)]
    stylus = payload["books"][0]["annotations"][1]
    assert stylus["annotation_id"] == "stylus"
    assert stylus["annotation_type"] == "markup"
    assert stylus["content_status"] == MARKER
    assert stylus["highlighted_text"] is None


def test_markdown_has_one_heading_per_book_and_no_empty_quote(mixed, fetch):
    response = fetch("/export.md")
    body = response.get_data(as_text=True)

    assert response.mimetype == "text/markdown"
    assert [line for line in body.splitlines() if line.startswith("# ")] == [
        "# Anchor", "# Beacon",
    ]
    assert "> Call me Ishmael" in body
    assert f"> [markup: {MARKER}]" in body
    assert f"> [sticker: {MARKER}]" in body
    assert "> [dogear]" in body


@pytest.mark.parametrize("extension", ["md", "csv", "json"])
def test_export_honours_the_filters_and_is_not_paged(
        add, fetch, monkeypatch, extension):
    from cps import annotations

    monkeypatch.setattr(annotations, "OVERVIEW_PAGE_SIZE", 1)
    add("one", highlighted_text="needle one")
    add("two", highlighted_text="needle two")
    add("three", highlighted_text="hay")

    body = fetch(f"/export.{extension}?q=needle").get_data(as_text=True)

    assert "needle one" in body and "needle two" in body
    assert "hay" not in body


def test_export_rejects_invalid_filters_and_unknown_formats(fetch):
    assert fetch("/export.csv?type=scribble").status_code == 400
    assert fetch("/export.xml").status_code == 404


def test_export_requires_a_login(client):
    assert client.get("/api/annotations/export.json").status_code == 401


def test_empty_export_is_still_well_formed(fetch):
    assert fetch("/export.json").get_json()["books"] == []
    assert _csv(fetch("/export.csv")) == []
    assert fetch("/export.md").status_code == 200
