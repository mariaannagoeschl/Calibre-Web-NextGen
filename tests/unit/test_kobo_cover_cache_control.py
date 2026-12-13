import inspect
from types import SimpleNamespace

import pytest
from flask import Flask, Response, g
from werkzeug.exceptions import NotFound

CURRENT_ID = "954e3c05-9fb6-48f9-a296-e0123092e0f5-1781104141-p120c752410"
BARE_ID = "954e3c05-9fb6-48f9-a296-e0123092e0f5"
STALE_ID = "954e3c05-9fb6-48f9-a296-e0123092e0f5-1700000000-p120c752410"


@pytest.fixture
def cover_env(monkeypatch):
    from cps import kobo
    from cps.services import user_cover

    state = SimpleNamespace(override=None, book=SimpleNamespace(id=1, has_cover=True), personal_version="v1")
    monkeypatch.setattr(kobo, "current_user", SimpleNamespace(id=17))
    monkeypatch.setattr(kobo, "_get_cover_image_id", lambda _book: CURRENT_ID)
    monkeypatch.setattr(kobo, "_serve_padded_cover_if_enabled", lambda *_a, **_k: None)
    monkeypatch.setattr(
        kobo.calibre_db, "get_book_by_uuid_for_kobo", lambda *_a, **_k: state.book,
    )
    monkeypatch.setattr(user_cover, "override_for_user", lambda *_a: state.override)
    monkeypatch.setattr(
        user_cover, "kobo_resource_version_for_user", lambda *_a, **_k: state.personal_version,
    )
    monkeypatch.setattr(
        user_cover, "send_override",
        lambda _row: Response(b"personal", mimetype="image/jpeg", headers={"Cache-Control": "no-cache"}),
    )
    monkeypatch.setattr(
        kobo.helper, "get_book_cover_with_uuid",
        lambda *_a, **_k: Response(b"cover", mimetype="image/jpeg", headers={"Cache-Control": "no-cache"}),
    )
    return state


def _request_cover(image_id, query=""):
    import cps
    from cps import kobo

    app = Flask(__name__)
    with app.test_request_context(f"/kobo/token/{image_id}/355/530/false/image.jpg{query}"):
        response = inspect.unwrap(kobo.HandleCoverImageRequest)(
            image_id, "355", "530", "", "false",
        )
        assert g._common_filters_user_specific is True
        return cps.protect_user_specific_catalog_responses(response)


def test_current_cover_id_is_stored_by_the_kobo(cover_env):
    from cps import helper

    response = _request_cover(CURRENT_ID)

    assert response.headers["Cache-Control"] == helper.COVER_VERSIONED_CACHE_CONTROL
    assert "no-store" not in response.headers["Cache-Control"]


@pytest.mark.parametrize("image_id", [BARE_ID, STALE_ID])
def test_unversioned_or_stale_cover_id_is_stored_but_revalidated(cover_env, image_id):
    response = _request_cover(image_id)

    assert response.headers["Cache-Control"] == "private, no-cache"


def test_placeholder_for_book_without_cover_is_revalidated(cover_env):
    cover_env.book = SimpleNamespace(id=1, has_cover=False)

    response = _request_cover(CURRENT_ID)

    assert response.headers["Cache-Control"] == "private, no-cache"


def test_personal_cover_with_current_template_version_is_stored(cover_env):
    from cps import helper

    cover_env.override = SimpleNamespace(user_id=17, book_id=1)

    response = _request_cover(CURRENT_ID, "?pc=v1")

    assert response.get_data() == b"personal"
    assert response.headers["Cache-Control"] == helper.COVER_VERSIONED_CACHE_CONTROL


def test_personal_cover_with_old_template_version_is_revalidated(cover_env):
    cover_env.override = SimpleNamespace(user_id=17, book_id=1)

    response = _request_cover(CURRENT_ID, "?pc=old")

    assert response.headers["Cache-Control"] == "private, no-cache"


def test_unknown_book_still_answers_404_without_proxy(cover_env, monkeypatch):
    from cps import kobo

    cover_env.book = None
    monkeypatch.setattr(kobo.helper, "get_book_cover_with_uuid", lambda *_a, **_k: None)
    monkeypatch.setattr(kobo.config, "config_kobo_proxy", False, raising=False)

    with pytest.raises(NotFound):
        _request_cover(BARE_ID)
