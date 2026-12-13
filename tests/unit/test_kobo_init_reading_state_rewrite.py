# SPDX-License-Identifier: GPL-3.0-or-later
"""``/v1/initialization`` must point ``reading_state`` at this server.

A Kobo that uses the init URLs literally, instead of swapping the store host for
its ``api_endpoint``, synced its library here but sent reading progress to the
Kobo Store.
"""

from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest
from flask import Blueprint

from .kobo_pairing_world import HEADERS, kobo_app  # noqa: F401

pytestmark = pytest.mark.unit

STORE_TEMPLATE = "https://storeapi.kobo.com/v1/library/{Ids}/state"
STATE_PATH = "/kobo/reader-token/v1/library/{Ids}/state"


@pytest.fixture
def init_resources(kobo_app, monkeypatch):
    monkeypatch.setattr(kobo_app.kobo.config, "config_external_port", 8093, raising=False)
    monkeypatch.setattr(kobo_app.kobo.config, "config_hardcover_annotations_sync", False, raising=False)
    web = Blueprint("web", __name__)
    web.add_url_rule("/", "index", lambda: "")
    kobo_app.app.register_blueprint(web)
    inner = kobo_app.app.wsgi_app

    class Wsgi:
        is_proxied = False

        def __call__(self, environ, start_response):
            return inner(environ, start_response)

    wsgi = Wsgi()
    kobo_app.app.wsgi_app = wsgi

    def ask(base_url, is_proxied):
        wsgi.is_proxied = is_proxied
        response = kobo_app.app.test_client().get(
            "/kobo/reader-token/v1/initialization", headers=HEADERS, base_url=base_url)
        assert response.status_code == 200
        return response.get_json()["Resources"]

    return ask


@pytest.mark.parametrize("store_proxy", [False, True])
@pytest.mark.parametrize("base_url, is_proxied, origin", [
    ("http://192.168.1.2", False, "http://192.168.1.2:8093"),
    ("https://books.example.org", True, "https://books.example.org"),
])
def test_reading_state_points_at_this_server(
        init_resources, kobo_app, monkeypatch, store_proxy, base_url, is_proxied, origin):
    monkeypatch.setattr(kobo_app.kobo.config, "config_kobo_proxy", store_proxy)
    monkeypatch.setattr(
        kobo_app.kobo, "make_request_to_kobo_store",
        lambda: SimpleNamespace(json=lambda: {"Resources": {"reading_state": STORE_TEMPLATE}}))

    resources = init_resources(base_url, is_proxied)

    assert resources["reading_state"] == origin + STATE_PATH


@pytest.mark.parametrize("method", ["GET", "PUT"])
def test_the_advertised_url_reaches_the_state_handler(init_resources, kobo_app, method):
    template = init_resources("http://192.168.1.2", False)["reading_state"]
    book_uuid = "11111111-2222-3333-4444-555555555555"
    path = urlsplit(template.replace("{Ids}", book_uuid)).path

    endpoint, values = kobo_app.app.url_map.bind("192.168.1.2").match(path, method=method)

    assert endpoint == "kobo.HandleStateRequest"
    assert values["book_uuid"] == book_uuid
