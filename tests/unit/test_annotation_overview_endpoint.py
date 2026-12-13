# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later

from datetime import datetime
from types import SimpleNamespace

import pytest
from flask import Flask

from tests.unit.annotation_overview_world import add, library, session, user  # noqa: F401


pytestmark = pytest.mark.unit


@pytest.fixture
def client(session, library, user, monkeypatch):
    from cps import annotations, ub, usermanagement
    from cps.cw_login import LoginManager

    monkeypatch.setattr(annotations, "calibre_db", library)
    monkeypatch.setattr(usermanagement, "config", SimpleNamespace(
        config_allow_reverse_proxy_header_login=False,
    ))
    app = Flask(__name__)
    app.secret_key = "test"
    manager = LoginManager()
    manager.init_app(app)

    @manager.request_loader
    def load(request):
        user_id = request.headers.get("X-Test-User")
        return session.get(ub.User, int(user_id)) if user_id else None

    app.register_blueprint(annotations.annotations_bp)
    return app.test_client()


@pytest.fixture
def fetch(client):
    def _fetch(query="", *, user_id=7):
        return client.get(
            f"/api/annotations{query}", headers={"X-Test-User": str(user_id)},
        )

    return _fetch


@pytest.fixture
def device(session):
    from cps import ub

    def _device(label, *, user_id=7):
        row = ub.Device(user_id=user_id, kind="kobo", display_name=label,
                        model="Clara BW", active=True, created_by="auto")
        session.add(row)
        session.commit()
        return row

    return _device


def test_signed_out_visitor_gets_401(client, add):
    add("private")

    response = client.get("/api/annotations")

    assert response.status_code == 401
    assert b"private" not in response.data


def test_route_is_read_only(client):
    for method in ("post", "put", "patch", "delete"):
        response = getattr(client, method)(
            "/api/annotations", headers={"X-Test-User": "7"},
        )
        assert response.status_code == 405


def test_payload_shape(session, add, device, fetch):
    from cps import ub

    reader = device("Clara")
    row = add(
        "a-1", book_id=4, highlight_color="#F6F3B3", note_text="thought",
        chapter_progress=0.25, origin_device_id=reader.id,
        created_at=datetime(2026, 12, 1, 8), client_modified_at=datetime(2026, 12, 2, 9),
    )
    session.add(ub.KoboAnnotationMaterialization(
        annotation_id=row.id, raw_annotation_json=b"{}", raw_location_json=b"{}",
        raw_client_modified_utc="2026-12-02T09:00:00Z", payload_sha256="0" * 64,
        provenance="kobo_cloud_seed", attachments_state="empty",
    ))
    session.commit()
    add("orphan", book_id=404)

    response = fetch()

    assert response.status_code == 200
    assert response.get_json() == {
        "annotations": [{
            "annotation_id": "a-1",
            "book_id": 4,
            "display_kind": "highlight_with_note",
            "raw_type": "highlight",
            "highlighted_text": "Text a-1",
            "note_text": "thought",
            "highlight_color": "yellow",
            "chapter_progress": 0.25,
            "position_type": None,
            "source": "kobo",
            "provenance": "kobo_cloud_seed",
            "attachments_state": "empty",
            "origin_device_id": reader.public_id,
            "assigned_device_id": None,
            "created_at": "2026-12-01T08:00:00+00:00",
            "modified_at": "2026-12-02T09:00:00+00:00",
        }],
        "books": {"4": {
            "id": 4, "title": "Anchor", "cover_url": None, "formats": [],
            "count": 1,
            "origins": [{"source": "kobo", "provenance": "kobo_cloud_seed", "count": 1}],
        }},
        "devices": {reader.public_id: {
            "label": "Clara", "model": "Clara BW", "type": "kobo",
        }},
        "totals_by_type": {"highlight_with_note": 1},
        "orphaned_count": 1,
        "colors": ["yellow"],
        "sources": ["kobo"],
        "has_unassigned": False,
        "next_cursor": None,
    }


def test_users_only_see_their_own_annotations_and_devices(
        session, add, device, fetch):
    from cps import ub

    session.add(ub.User(
        id=8, name="other", role=0, email="other@example.invalid",
        default_language="all", denied_tags="", allowed_tags="",
        denied_column_value="", allowed_column_value="",
    ))
    session.commit()
    foreign = device("Foreign", user_id=8)
    add("mine")
    add("theirs", user_id=8, origin_device_id=foreign.id)

    mine = fetch().get_json()
    theirs = fetch(user_id=8).get_json()

    assert [row["annotation_id"] for row in mine["annotations"]] == ["mine"]
    assert mine["devices"] == {}
    assert [row["annotation_id"] for row in theirs["annotations"]] == ["theirs"]
    response = fetch(f"?device={foreign.public_id}")
    assert response.status_code == 400
    assert response.get_json()["field"] == "device"


def test_filters_combine(add, device, fetch):
    clara, libra = device("Clara"), device("Libra")
    add("hit", book_id=4, origin_device_id=clara.id, highlight_color="#F6F3B3",
        highlighted_text="Moby Dick")
    add("other-color", book_id=4, origin_device_id=clara.id,
        highlight_color="#B2E1E8", highlighted_text="Moby Dick")
    add("other-device", book_id=4, origin_device_id=libra.id,
        highlight_color="#F6F3B3", highlighted_text="Moby Dick")
    add("other-book", book_id=1, origin_device_id=clara.id,
        highlight_color="#F6F3B3", highlighted_text="Moby Dick")
    add("no-device", book_id=4, source="webreader", highlighted_text="Moby Dick")

    def ids(query):
        response = fetch(query)
        assert response.status_code == 200
        return [row["annotation_id"] for row in response.get_json()["annotations"]]

    assert ids(
        f"?book_id=4&device={clara.public_id}&type=highlight&color=yellow"
        "&source=kobo&q=moby"
    ) == ["hit"]
    assert ids("?device=unknown") == ["no-device"]
    assert ids("?type=dogear") == []
    assert ids("?q=") == ids("")


def test_markup_row_is_listed_as_a_placeholder(add, fetch):
    add("stylus", annotation_type="markup", highlighted_text=None, note_text=None)

    payload = fetch().get_json()

    assert payload["totals_by_type"] == {"markup": 1}
    assert payload["annotations"][0]["display_kind"] == "markup"
    assert payload["annotations"][0]["raw_type"] == "markup"
    assert payload["annotations"][0]["highlighted_text"] is None


def test_listing_never_writes_the_derived_location(session, add, fetch):
    row = add("kobo", content_id="book!!chapter.xhtml",
              start_container_path="span#kobo\\.1\\.1",
              end_container_path="span#kobo\\.1\\.1")

    fetch()

    session.refresh(row)
    assert row.cfi_range is None


def test_cursor_walks_all_pages(add, fetch, monkeypatch):
    from cps import annotations

    monkeypatch.setattr(annotations, "OVERVIEW_PAGE_SIZE", 2)
    for index in range(5):
        add(f"a-{index}", chapter_progress=index / 10)

    seen, cursor = [], None
    for _page in range(3):
        payload = fetch(f"?cursor={cursor}" if cursor else "").get_json()
        seen += [row["annotation_id"] for row in payload["annotations"]]
        cursor = payload["next_cursor"]

    assert seen == [f"a-{index}" for index in range(5)]
    assert cursor is None


@pytest.mark.parametrize("query, field", [
    ("book_id=0", "book_id"),
    ("book_id=x", "book_id"),
    ("book_id=99999999999999999999", "book_id"),
    ("type=scribble", "type"),
    ("source=kindle", "source"),
    ("sort=random", "sort"),
    ("device=nope", "device"),
    ("cursor=%25%25", "cursor"),
    ("cursor=", "cursor"),
    ("q=" + "x" * 201, "q"),
])
def test_invalid_parameters_are_rejected(add, fetch, query, field):
    add("row")

    response = fetch(f"?{query}")

    assert response.status_code == 400
    assert response.get_json()["error"] == "invalid_filter"
    assert response.get_json()["field"] == field


def test_database_failure_is_reported_not_rendered_as_empty(fetch, monkeypatch):
    from sqlalchemy.exc import OperationalError

    from cps import annotations

    def fail(**_kwargs):
        raise OperationalError("select", {}, Exception("locked"))

    monkeypatch.setattr(annotations, "query_overview", fail)
    response = fetch()

    assert response.status_code == 500
    assert response.get_json() == {"error": "database_error"}
