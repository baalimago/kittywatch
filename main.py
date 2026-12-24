"""Kittywatch: a private page per cat, for its owner and its pet-guards.

Wasmer builds this app by detecting Flask and serving `main:app`, so the file
and variable names matter. The routes are here and the rest is in `kittywatch/`.
"""

import hashlib
import logging
import os
import re
import zipfile
from datetime import date, datetime, time, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

import psycopg
from flask import (
    Flask, Response, abort, jsonify, redirect, render_template, request, send_from_directory,
    url_for,
)

from kittywatch import photos, places, push, reminders, watches
from kittywatch.db import db

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 256 * 1024
app.config["MAX_FORM_MEMORY_SIZE"] = 256 * 1024
app.jinja_env.trim_blocks = app.jinja_env.lstrip_blocks = True

log = logging.getLogger("kittywatch")

RANDOM_ID = re.compile(r"[A-Za-z0-9_-]{16,64}")
TASK_KINDS = {"fed": "Food", "water": "Water", "litter": "Litter box", "other": "Something else"}
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
MAX_NAME = 80
MAX_TITLE = 120
MAX_NOTE = 2000
MAX_TEXT = 10000
MAX_ROWS = 40
MAX_PHOTOS_PER_CHECKIN = 30
MAX_STAY = timedelta(days=366)


class Invalid(Exception):
    """Something in a form has to be fixed. The message is shown to the person."""


# Reading requests

def clean(name, limit):
    # Postgres text can't hold NUL characters.
    value = request.form.get(name, "").replace("\x00", "").replace("\r\n", "\n")
    return value.strip()[:limit]


def parse(kind, raw):
    """`kind` is date or time. Returns None when it doesn't parse."""
    try:
        return kind.fromisoformat(raw)
    except ValueError:
        return None


def parse_id(raw):
    return int(raw) if re.fullmatch(r"[0-9]{1,18}", raw or "") else None


def token_from_url():
    token = request.args.get("watch", "")
    if not RANDOM_ID.fullmatch(token):
        abort(404)
    return token


def open_watch(conn, owner=False):
    watch = watches.find(conn, token_from_url())
    if watch is None:
        abort(404)
    if owner and not watch["is_owner"]:
        abort(403)
    return watch


def valid_timezone(conn, name):
    # The database uses it too, and an unknown one there would stop every reminder.
    try:
        ZoneInfo(name)
        with conn.transaction():
            conn.execute("SELECT now() AT TIME ZONE %s", (name,))
    except (KeyError, ValueError, OSError, psycopg.DataError):
        return False
    return True


# The cat's page

def render_watch(conn, watch, form=None, error=None):
    now = watches.local_now(watch)
    stays = watches.stays(conn, watch["id"])
    checkins = watches.log(conn, watch["id"])
    days = {}
    for checkin in checkins:
        days.setdefault(checkin["day"], []).append(checkin)
    agenda = watches.agenda(
        watches.visit_times(conn, watch["id"]), watches.tasks(conn, watch["id"]), checkins, now
    )
    stay = watches.current_stay(stays, now.date())
    return render_template(
        "watch.html",
        watch=watch,
        agenda=agenda,
        stay=stay,
        albums=[s for s in stays if s["ends_on"] < now.date()
                or (s is stay and s["ends_on"] == now.date() and agenda.finished)][::-1],
        days=days,
        latest=checkins[0] if checkins else None,
        today=now.date(),
        push_key=push.public_key(conn),
        greets=watch["home_lat"] is not None and not watch["is_owner"],
        form=form or {},
        form_tasks=set(form.getlist("task")) if form else set(),
        form_photos=watches.unused_photos(conn, watch["id"], form.getlist("photo")) if form else [],
        error=error,
    )


@app.get("/")
def home():
    if "watch" not in request.args:
        return render_template("home.html")
    with db() as conn:
        return render_watch(conn, open_watch(conn))


@app.post("/new")
def create_watch():
    cat_name = clean("cat_name", MAX_NAME)
    if not cat_name:
        return render_template("home.html", error="Please enter your cat's name."), 400
    with db() as conn:
        zone = clean("timezone", 64)
        token = watches.create(conn, cat_name, zone if valid_timezone(conn, zone) else "UTC")
    return redirect(url_for("edit_watch", watch=token), 303)


@app.post("/checkin")
def check_in():
    with db() as conn:
        watch = open_watch(conn)
        try:
            values, photo_ids = read_checkin(conn, watch)
        except Invalid as error:
            return render_watch(conn, watch, form=request.form, error=str(error)), 400
        watches.add_checkin(conn, watch["id"], values, photo_ids)
    return redirect(url_for("home", watch=watch["token"], _anchor="log"), 303)


def read_checkin(conn, watch):
    today = watches.local_now(watch).date()
    guard_name = clean("guard_name", MAX_NAME)
    note = clean("note", MAX_NOTE)
    day = parse(date, request.form.get("day", ""))
    photo_ids = request.form.getlist("photo")[:MAX_PHOTOS_PER_CHECKIN]
    chosen = request.form.getlist("task")
    done = [task for task in watches.tasks(conn, watch["id"]) if str(task["id"]) in chosen]
    visit = parse_id(request.form.get("visit"))
    if visit not in [time["id"] for time in watches.visit_times(conn, watch["id"])]:
        visit = None
    if not guard_name:
        raise Invalid("Please enter your name.")
    if day is None or not today - MAX_STAY <= day <= today:
        raise Invalid("Please pick a date from the past year, up to today.")
    if not (note or done or watches.unused_photos(conn, watch["id"], photo_ids)):
        raise Invalid("Tick something you did, write a note or add a photo.")
    return {
        "day": day,
        "guard_name": guard_name,
        "note": note,
        "visit_time_id": visit,
        "done_ids": [task["id"] for task in done],
        "done_titles": [task["title"] for task in done],
    }, photo_ids


@app.post("/checkin/<int:checkin_id>/delete")
def delete_checkin(checkin_id):
    with db() as conn:
        watch = open_watch(conn)
        gone = watches.delete_checkin(conn, watch["id"], checkin_id)
    photos.remove(gone)
    return redirect(url_for("home", watch=watch["token"], _anchor="log"), 303)


# The owner's setup

def render_edit(conn, watch, draft=None, error=None):
    today = watches.local_now(watch).date()
    stays = watches.stays(conn, watch["id"])
    draft = draft or {
        **watch,
        "home": places.show(watch["home_lat"], watch["home_lng"]),
        "stay": watches.current_stay(stays, today),
        "times": watches.visit_times(conn, watch["id"]),
        "tasks": watches.tasks(conn, watch["id"]),
    }
    return render_template(
        "edit.html", watch=watch, draft=draft, kinds=TASK_KINDS, weekdays=WEEKDAYS, error=error,
        past_stays=[stay for stay in stays if stay["ends_on"] < today][::-1],
    )


@app.route("/edit", methods=["GET", "POST"])
def edit_watch():
    with db() as conn:
        watch = open_watch(conn, owner=True)
        if request.method == "GET":
            return render_edit(conn, watch)
        draft = read_setup()
        try:
            stay = check_setup(conn, watch, draft)
        except Invalid as error:
            return render_edit(conn, watch, draft, str(error)), 400
        watches.update(conn, watch["id"], draft)
        watches.save_stay(conn, watch["id"], stay, **draft["stay"])
        watches.save_visit_times(conn, watch["id"], draft["times"])
        watches.save_tasks(conn, watch["id"], draft["tasks"])
    return redirect(url_for("home", watch=watch["token"]), 303)


def read_setup():
    """The form as typed, so that it can be shown again when something is wrong."""
    times, tasks = [], []
    for n in request.form.getlist("time_row")[:MAX_ROWS]:
        at = parse(time, request.form.get(f"time-{n}-at", ""))
        if at:
            times.append({
                "id": parse_id(request.form.get(f"time-{n}-id")),
                "at": at.replace(second=0, microsecond=0, tzinfo=None),
                "label": clean(f"time-{n}-label", MAX_TITLE),
            })
    for n in request.form.getlist("task_row")[:MAX_ROWS]:
        title = clean(f"task-{n}-title", MAX_TITLE)
        if not title:
            continue
        kind = request.form.get(f"task-{n}-kind")
        repeats = request.form.get(f"task-{n}-repeats")
        tasks.append({
            "id": parse_id(request.form.get(f"task-{n}-id")),
            "title": title,
            "details": clean(f"task-{n}-details", MAX_NOTE),
            "kind": kind if kind in TASK_KINDS else "other",
            "repeats": repeats if repeats in ("visit", "weekly", "date") else "visit",
            "weekdays": [d for d in range(1, 8)
                         if str(d) in request.form.getlist(f"task-{n}-weekdays")],
            "on_date": parse(date, request.form.get(f"task-{n}-date", "")),
        })
    return {
        "cat_name": clean("cat_name", MAX_NAME),
        "timezone": clean("timezone", 64),
        "food": clean("food", MAX_TEXT),
        "food_place": clean("food_place", MAX_TEXT),
        "meal_prep": clean("meal_prep", MAX_TEXT),
        "instructions": clean("instructions", MAX_TEXT),
        "home": clean("home", MAX_TITLE),
        "stay": {
            "starts_on": parse(date, request.form.get("starts_on", "")),
            "ends_on": parse(date, request.form.get("ends_on", "")),
        },
        "times": times,
        "tasks": tasks,
    }


def check_setup(conn, watch, draft):
    """Raises Invalid, or returns the stay that the form's dates are for, if any.
    Also turns the text in `home` into `home_lat` and `home_lng`."""
    if not draft["cat_name"]:
        raise Invalid("Please enter your cat's name.")
    if not valid_timezone(conn, draft["timezone"]):
        raise Invalid("Please pick a time zone, such as Europe/Stockholm.")
    home = places.parse(draft["home"])
    if draft["home"] and home is None:
        raise Invalid("Write where home is as two numbers, such as 59.329, 18.069.")
    draft["home_lat"], draft["home_lng"] = home or (None, None)
    for task in draft["tasks"]:
        if task["repeats"] == "weekly" and not task["weekdays"]:
            raise Invalid(f"Pick the days for “{task['title']}”.")
        if task["repeats"] == "date" and not task["on_date"]:
            raise Invalid(f"Pick the date for “{task['title']}”.")
    starts_on, ends_on = draft["stay"]["starts_on"], draft["stay"]["ends_on"]
    if (starts_on is None) != (ends_on is None):
        raise Invalid("Fill in both the first and the last day.")
    today = watches.local_now(watch).date()
    stays = watches.stays(conn, watch["id"])
    stay = watches.current_stay(stays, today)
    if starts_on:
        if not starts_on <= ends_on <= starts_on + MAX_STAY:
            raise Invalid("The last day has to be after the first, and within a year of it.")
        if ends_on < today:
            raise Invalid("The last day has already passed.")
        if any(s["starts_on"] <= ends_on and starts_on <= s["ends_on"]
               for s in stays if s is not stay):
            raise Invalid("Those days overlap with another stay.")
    return stay


@app.post("/delete")
def delete_watch():
    with db() as conn:
        watch = open_watch(conn, owner=True)
        if clean("confirm_name", MAX_NAME).casefold() != watch["cat_name"].casefold():
            error = f"To delete the page, type {watch['cat_name']} in the box at the bottom."
            return render_edit(conn, watch, error=error), 400
        gone = watches.delete(conn, watch["id"])
    photos.remove(gone)
    return redirect(url_for("home"), 303)


# Photos

@app.post("/photos")
def upload_photo():
    request.max_content_length = photos.MAX_UPLOAD
    with db() as conn:
        watch = open_watch(conn)
        if watches.photo_count(conn, watch["id"]) >= watches.MAX_PHOTOS:
            return jsonify(error="This cat's album is full."), 409
    # The slow part runs without holding a database connection.
    try:
        variants, width, height = photos.process(request.get_data(cache=False))
    except photos.BadPhoto:
        return jsonify(error="That file isn't a photo we can read."), 400
    photo_id = watches.new_id()
    photos.store(photo_id, variants)
    with db() as conn:
        watches.add_photo(conn, watch["id"], photo_id, width, height)
    return jsonify(
        id=photo_id, thumb=url_for("photo", photo_id=photo_id, variant="thumb", watch=watch["token"])
    ), 201


@app.get("/photos/<photo_id>/<variant>.jpg")
def photo(photo_id, variant):
    if variant not in photos.SIZES or not RANDOM_ID.fullmatch(photo_id):
        abort(404)
    with db() as conn:
        if not watches.has_photo(conn, token_from_url(), photo_id):
            abort(404)
    try:
        data = photos.open_photo(photo_id, variant)
    except FileNotFoundError:
        abort(404)
    with data:
        response = Response(data.read(), mimetype="image/jpeg")
    # A photo never changes, so this browser may keep it, but no shared cache may.
    response.headers["Cache-Control"] = "private, max-age=31536000, immutable"
    return response


@app.post("/photos/<photo_id>/delete")
def delete_photo(photo_id):
    with db() as conn:
        watch = open_watch(conn)
        found = watches.delete_photo(conn, watch["id"], photo_id)
    if found:
        photos.remove([photo_id])
    if request.accept_mimetypes.best == "application/json":
        return jsonify(deleted=found)
    return redirect(url_for("home", watch=watch["token"], _anchor="log"), 303)


# The album

def open_album(conn):
    watch = open_watch(conn)
    stay_id = parse_id(request.args.get("stay"))
    stay = next((s for s in watches.stays(conn, watch["id"]) if s["id"] == stay_id), None)
    if stay is None:
        abort(404)
    return watch, stay, watches.album(conn, watch["id"], stay)


@app.get("/album")
def album():
    with db() as conn:
        watch, stay, pictures = open_album(conn)
        stats = watches.album_stats(conn, watch["id"], stay)
    return render_template("album.html", watch=watch, stay=stay, pictures=pictures, stats=stats)


class ZipBuffer:
    """Collects what zipfile writes, so that it can be sent on piece by piece."""

    def __init__(self):
        self.parts = []

    def write(self, data):
        self.parts.append(bytes(data))
        return len(data)

    def flush(self):
        pass

    def take(self):
        data, self.parts = b"".join(self.parts), []
        return data


def zip_photos(pictures):
    buffer = ZipBuffer()
    # Stored, not compressed: JPEGs don't get any smaller.
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_STORED) as archive:
        for number, picture in enumerate(pictures, start=1):
            guard = re.sub(r"[^\w -]", "", picture["guard_name"]).strip() or "guard"
            name = f"{number:03} {picture['day']} {guard}.jpg"
            info = zipfile.ZipInfo(name, (*picture["day"].timetuple()[:3], 12, 0, 0))
            try:
                with photos.open_photo(picture["id"], "full") as data:
                    archive.writestr(info, data.read())
            except FileNotFoundError:
                log.error("A photo is missing from storage")
                continue
            yield buffer.take()
    yield buffer.take()


@app.get("/album.zip")
def album_zip():
    with db() as conn:
        _watch, stay, pictures = open_album(conn)
    if not pictures:
        abort(404)
    response = Response(zip_photos(pictures), mimetype="application/zip")
    response.headers.set("Content-Disposition", "attachment",
                         filename=f"kittywatch-{stay['starts_on']}.zip")
    return response


# Arriving

@app.post("/arrival")
def arrival():
    """Tells a guard's phone whether it is near the cat's home. The home itself is
    never sent to a guard, and the guard's position is not kept."""
    body = request.get_json(silent=True)
    body = body if isinstance(body, dict) else {}
    position = body.get("lat"), body.get("lng")
    if not all(type(n) in (int, float) for n in position) or not places.valid(*position):
        return jsonify(error="That isn't a position."), 400
    with db() as conn:
        watch = open_watch(conn)
    if watch["home_lat"] is None:
        abort(404)
    return jsonify(near=places.is_near(watch, *position))


# Web app and notifications

@app.get("/manifest.webmanifest")
def manifest():
    """One per link, so that the installed app opens this cat's page."""
    with db() as conn:
        watch = open_watch(conn)
    start = url_for("home", watch=watch["token"])
    icons = [
        {"src": url_for("static", filename=f"icons/{name}.png"), "sizes": f"{size}x{size}",
         "type": "image/png", "purpose": purpose}
        for name, size, purpose in (
            ("192", 192, "any"), ("512", 512, "any"), ("maskable-512", 512, "maskable"))
    ]
    response = jsonify(
        name=f"{watch['cat_name']} · Kittywatch", short_name=watch["cat_name"], id=start,
        start_url=start, scope="/", display="standalone",
        background_color="#f7b7bf", theme_color="#f0892b", icons=icons,
    )
    response.mimetype = "application/manifest+json"
    return response


@app.get("/sw.js")
def service_worker():
    # Served from the root, since a service worker only covers paths below its own.
    return send_from_directory(app.static_folder, "sw.js", mimetype="text/javascript")


@app.post("/push")
def subscribe():
    body = request.get_json(silent=True)
    body = body if isinstance(body, dict) else {}
    keys = body.get("keys") if isinstance(body.get("keys"), dict) else {}
    values = [body.get("endpoint"), keys.get("p256dh"), keys.get("auth")]
    if not all(isinstance(v, str) and 0 < len(v) < 2000 and v.isascii() for v in values) \
            or not push.valid_subscription(*values):
        return jsonify(error="This browser's push service isn't supported."), 400
    with db() as conn:
        watch = open_watch(conn)
        conn.execute(
            """INSERT INTO push_subscriptions (watch_id, endpoint, p256dh, auth, is_owner)
               VALUES (%s, %s, %s, %s, %s)
               ON CONFLICT (watch_id, endpoint) DO UPDATE SET
                   p256dh = excluded.p256dh, auth = excluded.auth, is_owner = excluded.is_owner""",
            (watch["id"], *values, watch["is_owner"]),
        )
        # Keeps one page from collecting devices without end.
        conn.execute(
            """DELETE FROM push_subscriptions WHERE watch_id = %(w)s AND endpoint NOT IN (
                   SELECT endpoint FROM push_subscriptions WHERE watch_id = %(w)s
                   ORDER BY created_at DESC LIMIT 20)""",
            {"w": watch["id"]},
        )
    return jsonify(subscribed=True), 201


@app.post("/push/delete")
def unsubscribe():
    body = request.get_json(silent=True)
    endpoint = body.get("endpoint") if isinstance(body, dict) else None
    with db() as conn:
        watch = open_watch(conn)
        conn.execute("DELETE FROM push_subscriptions WHERE watch_id = %s AND endpoint = %s",
                     (watch["id"], str(endpoint)))
    return jsonify(subscribed=False)


@app.post("/jobs/reminders")
def run_reminders():
    with db() as conn:
        found = reminders.collect(conn, datetime.now(timezone.utc))
        outbox = reminders.recipients(conn, found) if found else []
        key = push.server_key(conn) if outbox else None
        unused = reminders.tidy(conn)
    photos.remove(unused)
    gone = reminders.deliver(key, outbox)
    if gone:
        with db() as conn:
            reminders.forget(conn, gone)
    return {"status": "ok"}


@app.get("/healthz")
def healthz():
    with db() as conn:
        conn.execute("SELECT 1")
    photos.check_storage()
    return {"status": "ok"}


# Every response

@lru_cache(maxsize=256)
def _file_version(filename, _mtime):
    return hashlib.sha256((Path(app.static_folder) / filename).read_bytes()).hexdigest()[:12]


@app.url_defaults
def version_static_files(endpoint, values):
    """Adds ?v=<hash> to static links, so that browsers can cache them for good."""
    if endpoint == "static" and "v" not in values:
        try:
            path = Path(app.static_folder) / values["filename"]
            values["v"] = _file_version(values["filename"], path.stat().st_mtime_ns)
        except OSError:
            pass


@app.after_request
def set_headers(response):
    # The link is the only key to a cat's page: keep it out of caches,
    # search engines and the Referer header.
    if request.endpoint == "static":
        folder = request.view_args["filename"].partition("/")[0]
        if "v" in request.args or folder == "fonts":
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        elif folder == "art":
            # style.css links to these without a version, so changes take a day to show.
            response.headers["Cache-Control"] = "public, max-age=86400"
        else:
            response.headers["Cache-Control"] = "no-cache"
    elif response.status_code != 200 or request.endpoint != "photo":
        response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Robots-Tag"] = "noindex"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data: blob:; object-src 'none'; base-uri 'none'; "
        "frame-ancestors 'none'; form-action 'self'"
    )
    return response


def show_error(status, title, message, art="empty-box"):
    return render_template("error.html", title=title, message=message, art=art), status


@app.errorhandler(404)
def not_found(_error):
    return show_error(404, "No cat here",
                      "Check that you copied the whole link, or ask the owner to send it again.")


@app.errorhandler(403)
def owner_only(_error):
    return show_error(403, "Only the owner can do that",
                      "Open the owner's link to change this page.")


@app.errorhandler(KeyError)
def missing_setting(error):
    # Werkzeug's own bad-request KeyErrors are HTTPExceptions, handled elsewhere.
    if str(error.args[0]).startswith("DB_"):
        log.error("%s is not set. Attach a Postgres database to the app.", error.args[0])
        return unavailable()
    raise error


@app.errorhandler(psycopg.OperationalError)
def database_down(error):
    log.error("Database unavailable: %s", error)
    return unavailable()


@app.errorhandler(OSError)
def storage_down(error):
    log.error("Photo storage unavailable: %s", error)
    return unavailable()


def unavailable():
    return show_error(503, "Kittywatch is napping",
                      "Something we need can't be reached right now. Try again in a minute.", art="cat-asleep")


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", "8000")), debug=True)
