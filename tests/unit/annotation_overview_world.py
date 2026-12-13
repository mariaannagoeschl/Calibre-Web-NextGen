# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later

from types import SimpleNamespace
import sqlite3

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool


@pytest.fixture
def session(monkeypatch):
    from cps import ub

    engine = create_engine("sqlite:///:memory:")
    ub.Base.metadata.create_all(engine)
    db_session = sessionmaker(bind=engine)()
    monkeypatch.setattr(ub, "session", db_session)
    yield db_session
    db_session.close()


@pytest.fixture
def library():
    from cps import db

    def creator():
        connection = sqlite3.connect(":memory:", check_same_thread=False)
        connection.execute("ATTACH DATABASE ':memory:' AS calibre")
        return connection

    engine = create_engine(
        "sqlite+pysqlite://", creator=creator, poolclass=StaticPool,
    )
    db.Base.metadata.create_all(engine)
    metadata_session = sessionmaker(bind=engine)()
    titles = {1: "Cinder", 2: "äther", 3: "Beacon", 4: "Anchor"}
    metadata_session.execute(db.Books.__table__.insert(), [{
        "id": book_id, "title": title, "sort": title, "author_sort": "",
        "series_index": "1.0", "path": f"book-{book_id}", "has_cover": 0,
    } for book_id, title in titles.items()])
    metadata_session.commit()
    library = object.__new__(db.CalibreDB)
    library.session = metadata_session
    library.config = SimpleNamespace(config_restricted_column=0)
    library.reconnect_db = lambda *_args, **_kwargs: None
    yield library
    metadata_session.close()


@pytest.fixture
def user(session):
    from cps import ub

    row = ub.User(
        id=7, name="reader", role=0, email="reader@example.invalid",
        default_language="all", denied_tags="", allowed_tags="",
        denied_column_value="", allowed_column_value="",
    )
    session.add(row)
    session.commit()
    return row


@pytest.fixture
def add(session):
    from cps import ub

    def _add(annotation_id, **overrides):
        values = {
            "user_id": 7, "book_id": 1, "annotation_id": annotation_id,
            "source": "kobo", "annotation_type": "highlight",
            "highlighted_text": f"Text {annotation_id}",
        }
        values.update(overrides)
        row = ub.Annotation(**values)
        session.add(row)
        session.commit()
        return row

    return _add
