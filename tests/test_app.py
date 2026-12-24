"""Runs against the Postgres database that the DB_* variables point to."""

import re
from datetime import datetime, timedelta, timezone

import pytest

import main


@pytest.fixture
def client():
    return main.app.test_client()


def today():
    return datetime.now(timezone.utc).date()


def make_watch(client, name="Misse", instructions="Two scoops at 8"):
    response = client.post("/new", data={"cat_name": name, "instructions": instructions})
    assert response.status_code == 303
    return re.search(r"watch=([\w-]+)", response.location)[1]


def check_in(client, watch, **data):
    data = {"guard_name": "Ann", "day": str(today()), **data}
    return client.post(f"/checkin?watch={watch}", data=data)


def test_create_and_check_in(client):
    watch = make_watch(client)
    assert check_in(client, watch, fed="on", note="Purring").status_code == 303
    page = client.get(f"/?watch={watch}").text
    for text in ("Misse", "Two scoops at 8", "Ann", "Purring"):
        assert text in page
    assert page.count('class="done"') == 1


def test_each_watch_only_shows_its_own_details(client):
    first, second = make_watch(client), make_watch(client, "Sot", "Pills")
    check_in(client, first, note="Only for the first")
    page = client.get(f"/?watch={second}").text
    assert "Only for the first" not in page and "Misse" not in page


def test_edit(client):
    watch = make_watch(client)
    data = {"cat_name": "Misse II", "instructions": "Three scoops"}
    assert client.post(f"/edit?watch={watch}", data=data).status_code == 303
    page = client.get(f"/?watch={watch}").text
    assert "Misse II" in page and "Three scoops" in page and "Two scoops" not in page


@pytest.mark.parametrize("watch", ["", "short", "A" * 22, "'; DROP TABLE watches; --"])
def test_unknown_watch(client, watch):
    query = {"watch": watch}
    assert client.get("/", query_string=query).status_code == 404
    assert client.get("/edit", query_string=query).status_code == 404
    assert client.post("/checkin", query_string=query, data={}).status_code == 404


def test_rejected_check_in_keeps_what_was_typed(client):
    watch = make_watch(client)
    for bad in ({"guard_name": " "}, {"day": "nonsense"}, {"day": str(today() + timedelta(days=5))}):
        response = check_in(client, watch, **{"note": "Keep me", **bad})
        assert response.status_code == 400
        assert "Keep me" in response.text
    assert check_in(client, watch).status_code == 400
    assert "Check-ins will show up here" in client.get(f"/?watch={watch}").text


def test_text_is_escaped(client):
    watch = make_watch(client, "<script>alert(1)</script>", "nul\x00byte")
    page = client.get(f"/?watch={watch}").text
    assert "<script>alert(1)" not in page and "nulbyte" in page


def test_database_down(client, monkeypatch):
    monkeypatch.setenv("DB_PORT", "1")
    assert client.get("/healthz").status_code == 503
    monkeypatch.delenv("DB_HOST")
    assert client.get("/healthz").status_code == 503
