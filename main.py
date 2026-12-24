"""Kittywatch: a shared page per cat with care instructions and daily check-ins.

Wasmer builds this app by detecting Flask and serving `main:app`, so the file
and variable names matter.
"""

import logging
import os
import re
import secrets
import threading
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone

import psycopg
from flask import Flask, abort, redirect, render_template, request, url_for
from psycopg.rows import dict_row

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 64 * 1024

log = logging.getLogger("kittywatch")

WATCH_ID = re.compile(r"[A-Za-z0-9_-]{16,64}")
TASKS = {"fed": "Fed", "water": "Fresh water", "litter": "Litter scooped"}
MAX_NAME = 80
MAX_NOTE = 2000
MAX_INSTRUCTIONS = 10000
MAX_CHECKINS_SHOWN = 200

SCHEMA = """
CREATE TABLE IF NOT EXISTS watches (
    id           text PRIMARY KEY,
    cat_name     text NOT NULL,
    instructions text NOT NULL DEFAULT '',
    created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS checkins (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    watch_id   text NOT NULL REFERENCES watches (id) ON DELETE CASCADE,
    day        date NOT NULL,
    guard_name text NOT NULL,
    fed        boolean NOT NULL DEFAULT false,
    water      boolean NOT NULL DEFAULT false,
    litter     boolean NOT NULL DEFAULT false,
    note       text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS checkins_by_watch
    ON checkins (watch_id, day DESC, id DESC);
"""
# Any fixed number works: it stops two instances creating the tables at once.
SCHEMA_LOCK = 5488928

_schema_ready = False
_schema_guard = threading.Lock()


def _connect():
    return psycopg.connect(
        host=os.environ["DB_HOST"],
        port=os.environ["DB_PORT"],
        dbname=os.environ["DB_NAME"],
        user=os.environ["DB_USERNAME"],
        password=os.environ["DB_PASSWORD"],
        # Wasmer's certificate comes from a private CA, so "require" (encrypted,
        # chain not verified) is the strictest mode that works there.
        sslmode=os.environ.get("DB_SSLMODE", "require"),
        connect_timeout=10,
        row_factory=dict_row,
    )


@contextmanager
def db():
    """One connection per request; commits on success, rolls back on error."""
    global _schema_ready
    with _connect() as conn:
        if not _schema_ready:
            with _schema_guard:
                if not _schema_ready:
                    conn.execute("SELECT pg_advisory_xact_lock(%s)", (SCHEMA_LOCK,))
                    conn.execute(SCHEMA)
                    conn.commit()
                    _schema_ready = True
        yield conn


def clean(field, limit):
    # Postgres text can't hold NUL characters.
    value = request.form.get(field, "").replace("\x00", "").replace("\r\n", "\n")
    return value.strip()[:limit]


def watch_id_from_url():
    watch_id = request.args.get("watch", "")
    if not WATCH_ID.fullmatch(watch_id):
        abort(404)
    return watch_id


def get_watch(conn, watch_id):
    watch = conn.execute("SELECT * FROM watches WHERE id = %s", (watch_id,)).fetchone()
    if watch is None:
        abort(404)
    return watch


def parse_day(raw):
    """The guard's local date. It can differ from the server's by one day."""
    today = datetime.now(timezone.utc).date()
    try:
        day = date.fromisoformat(raw)
    except ValueError:
        return None
    if today - timedelta(days=366) <= day <= today + timedelta(days=1):
        return day
    return None


def render_watch(conn, watch, form=None, error=None):
    checkins = conn.execute(
        "SELECT * FROM checkins WHERE watch_id = %s ORDER BY day DESC, id DESC LIMIT %s",
        (watch["id"], MAX_CHECKINS_SHOWN),
    ).fetchall()
    days = {}
    for checkin in checkins:
        days.setdefault(checkin["day"], []).append(checkin)
    return render_template(
        "watch.html",
        watch=watch,
        days=days,
        latest=checkins[0] if checkins else None,
        tasks=TASKS,
        today=datetime.now(timezone.utc).date(),
        form=form or {},
        error=error,
    )


@app.get("/")
def home():
    if "watch" not in request.args:
        return render_template("home.html")
    watch_id = watch_id_from_url()
    with db() as conn:
        return render_watch(conn, get_watch(conn, watch_id))


@app.post("/new")
def create_watch():
    cat_name = clean("cat_name", MAX_NAME)
    instructions = clean("instructions", MAX_INSTRUCTIONS)
    if not cat_name:
        return render_template(
            "home.html", instructions=instructions, error="Please enter your cat's name."
        ), 400
    watch_id = secrets.token_urlsafe(16)
    with db() as conn:
        conn.execute(
            "INSERT INTO watches (id, cat_name, instructions) VALUES (%s, %s, %s)",
            (watch_id, cat_name, instructions),
        )
    return redirect(url_for("home", watch=watch_id), 303)


@app.route("/edit", methods=["GET", "POST"])
def edit_watch():
    watch_id = watch_id_from_url()
    with db() as conn:
        watch = get_watch(conn, watch_id)
        if request.method == "GET":
            return render_template("edit.html", watch=watch)
        cat_name = clean("cat_name", MAX_NAME)
        instructions = clean("instructions", MAX_INSTRUCTIONS)
        if not cat_name:
            draft = {**watch, "instructions": instructions}
            return render_template(
                "edit.html", watch=draft, error="Please enter your cat's name."
            ), 400
        conn.execute(
            "UPDATE watches SET cat_name = %s, instructions = %s WHERE id = %s",
            (cat_name, instructions, watch_id),
        )
    return redirect(url_for("home", watch=watch_id), 303)


@app.post("/checkin")
def check_in():
    watch_id = watch_id_from_url()
    guard_name = clean("guard_name", MAX_NAME)
    note = clean("note", MAX_NOTE)
    day = parse_day(request.form.get("day", ""))
    done = {task: task in request.form for task in TASKS}
    error = None
    if not guard_name:
        error = "Please enter your name."
    elif day is None:
        error = "Please pick a date from the past year, up to today."
    elif not note and not any(done.values()):
        error = "Tick something you did, or write a note."
    with db() as conn:
        watch = get_watch(conn, watch_id)
        if error:
            return render_watch(conn, watch, form=request.form, error=error), 400
        conn.execute(
            """INSERT INTO checkins (watch_id, day, guard_name, fed, water, litter, note)
               VALUES (%s, %s, %s, %s, %s, %s, %s)""",
            (watch_id, day, guard_name, done["fed"], done["water"], done["litter"], note),
        )
    return redirect(url_for("home", watch=watch_id, _anchor="log"), 303)


@app.get("/healthz")
def healthz():
    with db() as conn:
        conn.execute("SELECT 1")
    return {"status": "ok"}


@app.after_request
def set_headers(response):
    # The link is the only key to a cat's page: keep it out of caches,
    # search engines and the Referer header.
    if request.endpoint != "static":
        response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Robots-Tag"] = "noindex"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; form-action 'self'"
    )
    return response


@app.errorhandler(404)
def not_found(_error):
    return render_template(
        "error.html",
        title="No cat here",
        message="Check that you copied the whole link, or ask the owner to send it again.",
    ), 404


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


def unavailable():
    return render_template(
        "error.html",
        title="Kittywatch is napping",
        art="cat-asleep",
        message="The database can't be reached right now. Try again in a minute.",
    ), 503


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", "8000")), debug=True)
