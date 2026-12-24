"""The scheduled job: visit reminders, news for the owner, and tidying up.

Wasmer calls it every five minutes (see app.yaml). Anyone could call it, which
is harmless: each message is claimed in the database before it is sent, so an
extra call finds nothing left to do.
"""

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

from . import push

# A reminder still goes out this long after its time if a run was missed.
CATCH_UP = "30 minutes"

CLAIM_REMINDERS = f"""
WITH claimed AS (
    INSERT INTO reminders_sent (visit_time_id, day, at, late)
    SELECT v.id, d.day, v.at, k.late
    FROM watches w
    JOIN stays s ON s.watch_id = w.id
    JOIN visit_times v ON v.watch_id = w.id
    CROSS JOIN (VALUES (false, interval '0'), (true, interval '1 hour')) AS k (late, delay)
    CROSS JOIN LATERAL (
        SELECT (%(now)s AT TIME ZONE w.timezone)::date - n AS day FROM generate_series(0, 1) n
    ) d
    CROSS JOIN LATERAL (SELECT (d.day + v.at) AT TIME ZONE w.timezone + k.delay AS due) t
    WHERE s.ends_on >= %(now)s::date - 2 AND s.starts_on <= %(now)s::date + 1
      AND d.day BETWEEN s.starts_on AND s.ends_on
      AND %(now)s >= t.due AND %(now)s < t.due + interval '{CATCH_UP}'
      AND EXISTS (SELECT 1 FROM push_subscriptions p WHERE p.watch_id = w.id)
      AND NOT EXISTS (
          SELECT 1 FROM checkins c WHERE c.visit_time_id = v.id AND c.day = d.day)
    ON CONFLICT DO NOTHING
    RETURNING *
)
SELECT c.late, to_char(c.at, 'HH24:MI') AS at, v.label, w.id AS watch_id, w.cat_name
FROM claimed c JOIN visit_times v ON v.id = c.visit_time_id JOIN watches w ON w.id = v.watch_id
"""

CLAIM_CHECKINS = """
UPDATE checkins c SET announced = true FROM watches w
WHERE w.id = c.watch_id AND NOT c.announced
RETURNING c.watch_id, c.guard_name, c.done_titles, c.note, w.cat_name,
          (SELECT count(*) FROM photos p WHERE p.checkin_id = c.id) AS photos
"""

# The morning after the last day, at nine.
CLAIM_ALBUMS = """
UPDATE stays s SET album_announced = true FROM watches w
WHERE w.id = s.watch_id AND NOT s.album_announced
  AND s.ends_on BETWEEN %(now)s::date - 7 AND %(now)s::date
  AND %(now)s >= (s.ends_on + 1 + time '09:00') AT TIME ZONE w.timezone
  AND EXISTS (
      SELECT 1 FROM photos p JOIN checkins c ON c.id = p.checkin_id
      WHERE p.watch_id = w.id AND c.day BETWEEN s.starts_on AND s.ends_on)
RETURNING s.id AS stay_id, w.id AS watch_id, w.cat_name
"""


def _visit_message(row):
    name, label = row["cat_name"], f" ({row['label']})" if row["label"] else ""
    if row["late"]:
        return {"title": f"Nobody has checked in on {name}",
                "body": f"The {row['at']} visit{label} is an hour late."}
    return {"title": f"Time to visit {name}", "body": f"The {row['at']} visit{label} is up."}


def _checkin_message(row):
    parts = [", ".join(row["done_titles"])]
    if row["photos"]:
        parts.append("1 new photo" if row["photos"] == 1 else f"{row['photos']} new photos")
    parts.append(row["note"])
    return {"title": f"{row['guard_name']} visited {row['cat_name']}",
            "body": ". ".join(part for part in parts if part)[:300]}


def collect(conn, now):
    """Claim what is due. Returns [(watch_id, for_guards, for_owners, page, message)]."""
    found = []
    for row in conn.execute(CLAIM_REMINDERS, {"now": now}).fetchall():
        # The owner only hears about a visit once it is late.
        found.append((row["watch_id"], True, row["late"], "/", _visit_message(row)))
    for row in conn.execute(CLAIM_CHECKINS).fetchall():
        found.append((row["watch_id"], False, True, "/", _checkin_message(row)))
    for row in conn.execute(CLAIM_ALBUMS, {"now": now}).fetchall():
        message = {"title": f"{row['cat_name']}'s album is ready",
                   "body": "Put your paws up and play the slideshow."}
        found.append((row["watch_id"], True, True, f"/album?stay={row['stay_id']}", message))
    return found


def recipients(conn, found):
    """Pair each message with the devices that it goes to."""
    devices = defaultdict(list)
    for row in conn.execute(
        """SELECT p.*, CASE WHEN p.is_owner THEN w.owner_id ELSE w.id END AS token
           FROM push_subscriptions p JOIN watches w ON w.id = p.watch_id
           WHERE p.watch_id = ANY(%s)""",
        (list({item[0] for item in found}),),
    ).fetchall():
        devices[row["watch_id"]].append(row)
    outbox = []
    for watch_id, for_guards, for_owners, page, message in found:
        for device in devices[watch_id]:
            if for_owners if device["is_owner"] else for_guards:
                joiner = "&" if "?" in page else "?"
                url = f"{page}{joiner}watch={device['token']}"
                outbox.append((device, {**message, "url": url}))
    return outbox


def deliver(key, outbox):
    """Send everything. Returns the devices that no longer want messages."""
    if not outbox:
        return []
    with ThreadPoolExecutor(8) as pool:
        alive = list(pool.map(lambda item: push.send(key, *item), outbox))
    return [device for (device, _), ok in zip(outbox, alive) if not ok]


def forget(conn, devices):
    for device in devices:
        conn.execute("DELETE FROM push_subscriptions WHERE watch_id = %s AND endpoint = %s",
                     (device["watch_id"], device["endpoint"]))


def tidy(conn):
    """Drop photos that were uploaded but never checked in. Returns their ids."""
    conn.execute("DELETE FROM reminders_sent WHERE day < current_date - 7")
    rows = conn.execute(
        """DELETE FROM photos WHERE checkin_id IS NULL AND created_at < now() - interval '1 day'
           RETURNING id"""
    ).fetchall()
    return [row["id"] for row in rows]
