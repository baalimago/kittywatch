"""Queries for a cat's page. Every one is tied to a watch that was looked up by
its random id, so nothing is reachable without a link."""

import secrets
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

MAX_LOG = 200
MAX_PHOTOS = 1000
LATE_AFTER = timedelta(hours=1)

DEFAULT_TASKS = (
    {"title": "Food", "kind": "fed", "repeats": "visit", "weekdays": []},
    {"title": "Fresh water", "kind": "water", "repeats": "visit", "weekdays": []},
    {"title": "Scoop the litter box", "kind": "litter", "repeats": "weekly",
     "weekdays": [1, 2, 3, 4, 5, 6, 7]},
)


def new_id():
    return secrets.token_urlsafe(16)


def find(conn, token):
    """The watch that a link opens, with `is_owner` and `token`, or None."""
    watch = conn.execute(
        "SELECT * FROM watches WHERE id = %(t)s OR owner_id = %(t)s", {"t": token}
    ).fetchone()
    if watch:
        watch["is_owner"] = token == watch.pop("owner_id")
        watch["token"] = token
    return watch


def create(conn, cat_name, timezone):
    owner_id, watch_id = new_id(), new_id()
    conn.execute(
        "INSERT INTO watches (id, owner_id, cat_name, timezone) VALUES (%s, %s, %s, %s)",
        (watch_id, owner_id, cat_name, timezone),
    )
    save_tasks(conn, watch_id, [{"id": None, "details": "", "on_date": None, **task}
                                for task in DEFAULT_TASKS])
    return owner_id


def update(conn, watch_id, values):
    conn.execute(
        """UPDATE watches SET cat_name = %(cat_name)s, timezone = %(timezone)s,
               food = %(food)s, food_place = %(food_place)s, meal_prep = %(meal_prep)s,
               instructions = %(instructions)s,
               home_lat = %(home_lat)s, home_lng = %(home_lng)s
           WHERE id = %(id)s""",
        {**values, "id": watch_id},
    )


def delete(conn, watch_id):
    """Delete everything. Returns the photo ids, to remove from storage after commit."""
    photos = conn.execute("SELECT id FROM photos WHERE watch_id = %s", (watch_id,)).fetchall()
    conn.execute("DELETE FROM watches WHERE id = %s", (watch_id,))
    return [photo["id"] for photo in photos]


def local_now(watch):
    return datetime.now(ZoneInfo(watch["timezone"]))


# Schedule

def visit_times(conn, watch_id):
    return conn.execute(
        "SELECT id, at, label FROM visit_times WHERE watch_id = %s ORDER BY at, id", (watch_id,)
    ).fetchall()


def tasks(conn, watch_id):
    return conn.execute(
        "SELECT * FROM tasks WHERE watch_id = %s ORDER BY position, id", (watch_id,)
    ).fetchall()


def stays(conn, watch_id):
    return conn.execute(
        "SELECT * FROM stays WHERE watch_id = %s ORDER BY starts_on, id", (watch_id,)
    ).fetchall()


def current_stay(all_stays, today):
    """The stay under way, or else the next one."""
    return next((stay for stay in all_stays if stay["ends_on"] >= today), None)


def _replace(conn, table, columns, watch_id, rows):
    """Make the table's rows for this watch match `rows`, keeping known ids."""
    kept = [row["id"] for row in rows if row["id"]]
    conn.execute(
        f"DELETE FROM {table} WHERE watch_id = %s AND id <> ALL(%s::bigint[])", (watch_id, kept)
    )
    names = ", ".join(columns)
    slots = ", ".join(f"%({column})s" for column in columns)
    for row in rows:
        values = {**row, "watch_id": watch_id}
        if row["id"]:
            conn.execute(
                f"UPDATE {table} SET ({names}) = ROW({slots})"
                " WHERE id = %(id)s AND watch_id = %(watch_id)s", values)
        else:
            conn.execute(
                f"INSERT INTO {table} (watch_id, {names}) VALUES (%(watch_id)s, {slots})", values)


def save_visit_times(conn, watch_id, rows):
    _replace(conn, "visit_times", ("at", "label"), watch_id, rows)


def save_tasks(conn, watch_id, rows):
    rows = [{**row, "position": position} for position, row in enumerate(rows)]
    _replace(conn, "tasks",
             ("title", "details", "kind", "repeats", "weekdays", "on_date", "position"),
             watch_id, rows)


def save_stay(conn, watch_id, stay, starts_on, ends_on):
    """Change `stay`, or add one when it is None. No dates removes it."""
    if stay and starts_on:
        conn.execute("UPDATE stays SET starts_on = %s, ends_on = %s WHERE id = %s",
                     (starts_on, ends_on, stay["id"]))
    elif stay:
        conn.execute("DELETE FROM stays WHERE id = %s", (stay["id"],))
    elif starts_on:
        conn.execute("INSERT INTO stays (watch_id, starts_on, ends_on) VALUES (%s, %s, %s)",
                     (watch_id, starts_on, ends_on))


# What there is to do on a day

@dataclass
class Agenda:
    visits: list = field(default_factory=list)  # visit times, each with `state` and `checkin`
    each_visit: list = field(default_factory=list)  # tasks
    today_only: list = field(default_factory=list)  # tasks, each with `checkin` once done

    @property
    def next_visit(self):
        return next((visit for visit in self.visits if visit["state"] != "done"), None)

    @property
    def finished(self):
        return bool(self.visits) and self.next_visit is None


def is_on(task, day):
    if task["repeats"] == "weekly":
        return day.isoweekday() in task["weekdays"]
    return task["repeats"] == "visit" or task["on_date"] == day


def agenda(times, all_tasks, checkins, now):
    """`checkins` has to include all of today's."""
    today = [checkin for checkin in checkins if checkin["day"] == now.date()]
    result = Agenda()
    for time in times:
        checkin = next((c for c in today if c["visit_time_id"] == time["id"]), None)
        due = datetime.combine(now.date(), time["at"], now.tzinfo)
        if checkin:
            state = "done"
        elif now >= due + LATE_AFTER:
            state = "late"
        elif now >= due:
            state = "due"
        else:
            state = "later"
        result.visits.append({**time, "state": state, "checkin": checkin})
    for task in all_tasks:
        if not is_on(task, now.date()):
            continue
        if task["repeats"] == "visit":
            result.each_visit.append(task)
        else:
            checkin = next((c for c in today if task["id"] in c["done_ids"]), None)
            result.today_only.append({**task, "checkin": checkin})
    return result


# Check-ins and photos

def log(conn, watch_id):
    """Check-ins, newest first, each with its photos."""
    checkins = conn.execute(
        """SELECT c.*, v.at AS visit_at, v.label AS visit_label
           FROM checkins c LEFT JOIN visit_times v ON v.id = c.visit_time_id
           WHERE c.watch_id = %s ORDER BY c.day DESC, c.id DESC LIMIT %s""",
        (watch_id, MAX_LOG),
    ).fetchall()
    by_id = {checkin["id"]: checkin for checkin in checkins}
    for checkin in checkins:
        checkin["photos"] = []
    for photo in conn.execute(
        """SELECT id, checkin_id, width, height FROM photos
           WHERE checkin_id = ANY(%s) ORDER BY position, id""",
        (list(by_id),),
    ):
        by_id[photo["checkin_id"]]["photos"].append(photo)
    return checkins


def add_checkin(conn, watch_id, values, photo_ids):
    checkin = conn.execute(
        """INSERT INTO checkins
               (watch_id, day, guard_name, note, visit_time_id, done_ids, done_titles)
           VALUES (%(watch_id)s, %(day)s, %(guard_name)s, %(note)s, %(visit_time_id)s,
                   %(done_ids)s, %(done_titles)s)
           RETURNING id""",
        {**values, "watch_id": watch_id},
    ).fetchone()
    conn.execute(
        """UPDATE photos p SET checkin_id = %s, position = u.position
           FROM unnest(%s::text[]) WITH ORDINALITY AS u (id, position)
           WHERE p.id = u.id AND p.watch_id = %s AND p.checkin_id IS NULL""",
        (checkin["id"], photo_ids, watch_id),
    )


def delete_checkin(conn, watch_id, checkin_id):
    """Returns the photo ids, to remove from storage after commit."""
    photos = conn.execute(
        "SELECT id FROM photos WHERE watch_id = %s AND checkin_id = %s", (watch_id, checkin_id)
    ).fetchall()
    conn.execute("DELETE FROM checkins WHERE watch_id = %s AND id = %s", (watch_id, checkin_id))
    return [photo["id"] for photo in photos]


def photo_count(conn, watch_id):
    return conn.execute(
        "SELECT count(*) AS n FROM photos WHERE watch_id = %s", (watch_id,)
    ).fetchone()["n"]


def add_photo(conn, watch_id, photo_id, width, height):
    conn.execute("INSERT INTO photos (id, watch_id, width, height) VALUES (%s, %s, %s, %s)",
                 (photo_id, watch_id, width, height))


def has_photo(conn, token, photo_id):
    return conn.execute(
        """SELECT 1 FROM photos p JOIN watches w ON w.id = p.watch_id
           WHERE p.id = %(photo)s AND (w.id = %(t)s OR w.owner_id = %(t)s)""",
        {"photo": photo_id, "t": token},
    ).fetchone() is not None


def delete_photo(conn, watch_id, photo_id):
    return conn.execute("DELETE FROM photos WHERE watch_id = %s AND id = %s",
                        (watch_id, photo_id)).rowcount > 0


def unused_photos(conn, watch_id, photo_ids):
    return conn.execute(
        """SELECT id, width, height FROM photos
           WHERE watch_id = %s AND id = ANY(%s) AND checkin_id IS NULL""",
        (watch_id, photo_ids),
    ).fetchall()


def album(conn, watch_id, stay):
    """The stay's photos, oldest first, with who took them and when."""
    return conn.execute(
        """SELECT p.id, p.width, p.height, c.id AS checkin_id, c.day, c.guard_name, c.note
           FROM photos p JOIN checkins c ON c.id = p.checkin_id
           WHERE p.watch_id = %s AND c.day BETWEEN %s AND %s
           ORDER BY c.day, c.id, p.position, p.id""",
        (watch_id, stay["starts_on"], stay["ends_on"]),
    ).fetchall()


def album_stats(conn, watch_id, stay):
    return conn.execute(
        """SELECT count(*) AS checkins, count(DISTINCT day) AS days,
                  array_agg(DISTINCT guard_name) AS guards
           FROM checkins WHERE watch_id = %s AND day BETWEEN %s AND %s""",
        (watch_id, stay["starts_on"], stay["ends_on"]),
    ).fetchone()
