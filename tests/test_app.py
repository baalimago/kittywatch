"""Runs against the Postgres database that the DB_* variables point to."""

import io
import zipfile
from datetime import timedelta

import pytest
from PIL import Image

from kittywatch import db as database, places

from .helpers import check_in, ids, make_watch, save, today, two_visits, upload


def test_plan_and_check_in(client):
    owner, guard = make_watch(client, **two_visits(food="Half a tin"))
    page = client.get(f"/?watch={guard}").text
    for text in ("Half a tin", "Breakfast", "Dinner", "Nail trim", "Day 1 of 1"):
        assert text in page
    visits, tasks = ids(page, "visit"), ids(page, "task")
    assert len(visits) == len(tasks) == 2

    assert check_in(client, guard, visit=visits[0], task=tasks, note="Purring").status_code == 303
    page = client.get(f"/?watch={guard}").text
    assert "Purring" in page and "Done by Ann" in page
    assert page.count('class="done"') == 2
    # The one-off is done for today, and food is asked for again at the next visit.
    assert ids(page, "task") == tasks[:1]
    assert "album is ready" not in page

    check_in(client, guard, visit=visits[1], task=tasks[:1])
    assert "album is ready" in client.get(f"/?watch={owner}").text


def test_only_the_owner_can_change_things(client):
    owner, guard = make_watch(client, "Misse")
    assert client.get(f"/edit?watch={guard}").status_code == 403
    assert save(client, guard, cat_name="Hacked").status_code == 403
    data = {"confirm_name": "Misse"}
    assert client.post(f"/delete?watch={guard}", data=data).status_code == 403
    for path in ("/", "/manifest.webmanifest"):
        page = client.get(f"{path}?watch={guard}").text
        assert "Misse" in page and owner not in page and "Hacked" not in page


def test_each_link_only_opens_its_own_cat(client, jpeg):
    (_, first), (other_owner, second) = make_watch(client), make_watch(client, "Sot")
    photo = upload(client, first, jpeg()).json["id"]
    check_in(client, first, note="Only for the first", photo=photo)
    page = client.get(f"/?watch={second}").text
    assert "Only for the first" not in page and "Misse" not in page
    for token in (second, other_owner, "A" * 22):
        assert client.get(f"/photos/{photo}/full.jpg?watch={token}").status_code == 404
        client.post(f"/photos/{photo}/delete?watch={token}")
    assert client.get(f"/photos/{photo}/full.jpg").status_code == 404
    assert client.get(f"/photos/{photo}/full.jpg?watch={first}").status_code == 200
    # Nor can it be put into another cat's log.
    assert check_in(client, second, photo=photo).status_code == 400


@pytest.mark.parametrize("watch", ["", "short", "A" * 22, "'; DROP TABLE watches; --"])
def test_unknown_watch(client, watch):
    query = {"watch": watch}
    for path in ("/", "/edit", "/album", "/album.zip", "/manifest.webmanifest"):
        assert client.get(path, query_string=query).status_code == 404
    for path in ("/checkin", "/edit", "/delete", "/photos", "/push", "/push/delete"):
        valid = {"endpoint": "https://fcm.googleapis.com/x", "keys": {}}
        assert client.post(path, query_string=query, json=valid).status_code in (400, 404)


def test_photos(client, jpeg, photo_dir):
    owner, guard = make_watch(client, **two_visits())
    uploaded = upload(client, guard, jpeg())
    assert uploaded.status_code == 201
    photo = uploaded.json["id"]
    response = client.get(f"/photos/{photo}/full.jpg?watch={guard}")
    assert response.headers["Cache-Control"].startswith("private")
    image = Image.open(io.BytesIO(response.data))
    assert image.size == (1024, 2048)  # upright and shrunk
    assert not image.getexif() and b"Exif" not in response.data
    assert Image.open(io.BytesIO(client.get(uploaded.json["thumb"]).data)).size == (320, 640)

    assert check_in(client, guard, photo=photo).status_code == 303
    assert photo in client.get(f"/?watch={owner}").text

    with database.db() as conn:
        stay = conn.execute("SELECT id FROM stays WHERE watch_id = %s", (guard,)).fetchone()["id"]
    assert photo in client.get(f"/album?watch={guard}&stay={stay}").text
    archive = client.get(f"/album.zip?watch={guard}&stay={stay}")
    names = zipfile.ZipFile(io.BytesIO(archive.data)).namelist()
    assert names == [f"001 {today()} Ann.jpg"]

    page = client.get(f"/?watch={guard}").text
    checkin = page.split("/checkin/")[1].split("/")[0]
    client.post(f"/checkin/{checkin}/delete?watch={guard}")
    assert client.get(f"/photos/{photo}/full.jpg?watch={guard}").status_code == 404
    assert not list(photo_dir.rglob("*.jpg"))


@pytest.mark.parametrize("data", [b"", b"not a photo", b"GIF89a\x01\x00\x01\x00\x00\x00\x00;"])
def test_bad_photos_are_refused(client, data):
    _, guard = make_watch(client)
    assert upload(client, guard, data).status_code == 400


def test_huge_uploads_are_refused(client):
    _, guard = make_watch(client)
    assert upload(client, guard, b"\0" * (16 * 1024 * 1024)).status_code == 413


def test_editing_keeps_rows_and_their_history(client):
    owner, guard = make_watch(client, **two_visits())
    page = client.get(f"/?watch={guard}").text
    visits, tasks = ids(page, "visit"), ids(page, "task")
    check_in(client, guard, visit=visits[0], task=tasks[0])
    changed = two_visits(**{
        "time-1-id": visits[0], "time-1-at": "07:30", "time-2-at": "",
        "task-1-id": tasks[0], "task-1-title": "Wet food", "task-2-title": "",
        "ends_on": str(today() + timedelta(days=3)),
    })
    assert save(client, owner, **changed).status_code == 303
    page = client.get(f"/?watch={guard}").text
    assert ids(page, "visit") == visits[:1] and ids(page, "task") == tasks[:1]
    assert "07:30" in page and "Wet food" in page and "Day 1 of 4" in page
    assert '<span class="done">Food</span>' in page


def test_a_row_of_another_cat_cannot_be_changed(client):
    _, guard = make_watch(client, **two_visits())
    visit = ids(client.get(f"/?watch={guard}").text, "visit")[0]
    make_watch(client, "Sot", **two_visits(**{"time-1-id": visit, "time-1-label": "Stolen"}))
    assert "Stolen" not in client.get(f"/?watch={guard}").text


@pytest.mark.parametrize("bad", [
    {"cat_name": " "},
    {"timezone": "Mars/Olympus"},
    {"timezone": "../etc/passwd"},
    {"home": "the red house"},
    {"ends_on": ""},
    {"ends_on": "2020-01-01"},
    {"task-1-repeats": "weekly"},
    {"task-2-date": "soon"},
])
def test_rejected_setup_keeps_what_was_typed(client, bad):
    owner, _ = make_watch(client)
    response = save(client, owner, **two_visits(**{"meal_prep": "Keep me", **bad}))
    assert response.status_code == 400
    assert "Keep me" in response.text and "Breakfast" in response.text


def test_rejected_check_in_keeps_what_was_typed(client, jpeg):
    _, guard = make_watch(client)
    photo = upload(client, guard, jpeg(80, 60)).json["id"]
    for bad in ({"guard_name": " "}, {"day": "nonsense"}, {"day": str(today() + timedelta(days=5))}):
        response = check_in(client, guard, **{"note": "Keep me", "photo": photo, **bad})
        assert response.status_code == 400
        assert "Keep me" in response.text and photo in response.text
    assert check_in(client, guard).status_code == 400
    assert "Check-ins will show up here" in client.get(f"/?watch={guard}").text


def test_delete_everything(client, jpeg, photo_dir):
    owner, guard = make_watch(client)
    check_in(client, guard, photo=upload(client, guard, jpeg()).json["id"])
    assert client.post(f"/delete?watch={owner}", data={"confirm_name": "no"}).status_code == 400
    assert client.post(f"/delete?watch={owner}", data={"confirm_name": "misse"}).status_code == 303
    assert client.get(f"/?watch={guard}").status_code == 404
    assert not list(photo_dir.rglob("*.jpg"))


def arrive(client, token, lat, lng):
    return client.post(f"/arrival?watch={token}", json={"lat": lat, "lng": lng})


def test_arriving(client):
    owner, guard = make_watch(client)
    assert arrive(client, guard, 59.3293, 18.0686).status_code == 404
    assert 'id="arrive"' not in client.get(f"/?watch={guard}").text

    assert save(client, owner, home="59.32934° N, 18.06861° E").status_code == 303
    assert 'value="59.329, 18.069"' in client.get(f"/edit?watch={owner}").text
    page = client.get(f"/?watch={guard}").text
    assert 'id="arrive"' in page and "59.32" not in page and "18.06" not in page
    assert 'id="arrive"' not in client.get(f"/?watch={owner}").text

    assert arrive(client, guard, 59.3310, 18.0690).json == {"near": True}  # 220 m
    assert arrive(client, guard, 59.3330, 18.0690).json == {"near": False}  # 440 m
    assert arrive(client, "A" * 22, 59.3293, 18.0686).status_code == 404
    for lat, lng in ((None, 1), ("59", "18"), (True, 1), (91, 0), (0, 181), (float("nan"), 0)):
        assert arrive(client, guard, lat, lng).status_code == 400

    assert save(client, owner, home="").status_code == 303
    assert arrive(client, guard, 59.3293, 18.0686).status_code == 404


@pytest.mark.parametrize("text, expected", [
    ("59.32934, 18.06861", (59.329, 18.069)),
    ("(-33.8568, 151.2153)", (-33.857, 151.215)),
    ("33.8568° S 70.5° W", (-33.857, -70.5)),
    ("0, 0", (0, 0)),
    ("Main Street 1", None),
    ("59.3", None),
    ("95, 18", None),
    ("18.0, 200", None),
])
def test_reading_coordinates(text, expected):
    assert places.parse(text) == expected


def test_text_is_escaped(client):
    owner, guard = make_watch(client, "<script>alert(1)</script>", instructions="nul\x00byte")
    page = client.get(f"/?watch={guard}").text
    assert "<script>alert(1)" not in page and "nulbyte" in page


def test_caching(client):
    page = client.get("/")
    assert page.headers["Cache-Control"] == "no-store"
    link = page.text.split('rel="stylesheet" href="')[1].split('"')[0]
    assert "immutable" in client.get(link).headers["Cache-Control"]
    assert client.get("/static/app.js").headers["Cache-Control"] == "no-cache"


def test_upgrading_a_page_from_the_first_version():
    """Its one link keeps working, and can still edit."""
    from kittywatch.schema import FIRST_VERSION
    with database.db():
        pass  # the real tables exist, so the scratch schema below can't be mistaken for them
    conn = database._connect()
    try:
        conn.execute("CREATE SCHEMA upgrade_test")
        conn.execute("SET search_path TO upgrade_test")
        conn.execute(FIRST_VERSION)
        conn.execute("INSERT INTO watches (id, cat_name) VALUES ('old', 'Misse')")
        conn.execute("""INSERT INTO checkins (watch_id, day, guard_name, fed, litter)
                        VALUES ('old', current_date, 'Ann', true, true)""")
        conn.commit()
        database.migrate(conn)
        database.migrate(conn)
        assert conn.execute("SELECT owner_id FROM watches").fetchone()["owner_id"] == "old"
        assert conn.execute("SELECT count(*) AS n FROM tasks").fetchone()["n"] == 3
        done = conn.execute("SELECT done_titles, announced FROM checkins").fetchone()
        assert done == {"done_titles": ["Fed", "Litter scooped"], "announced": True}
    finally:
        conn.rollback()
        conn.execute("DROP SCHEMA IF EXISTS upgrade_test CASCADE")
        conn.commit()
        conn.close()


def test_a_dropped_connection_is_replaced(client, monkeypatch):
    client.get("/healthz")
    monkeypatch.setattr(database, "TRUST_SECONDS", 0)
    database._idle.queue[-1][0].close()
    assert client.get("/healthz").status_code == 200


def test_database_or_storage_down(client, monkeypatch):
    monkeypatch.setenv("PHOTO_DIR", "/proc/nowhere")
    assert client.get("/healthz").status_code == 503
    monkeypatch.undo()
    database.close_idle()
    monkeypatch.setenv("DB_PORT", "1")
    assert client.get("/healthz").status_code == 503
    monkeypatch.delenv("DB_HOST")
    assert client.get("/healthz").status_code == 503
