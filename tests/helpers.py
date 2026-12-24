import re
from datetime import datetime, timezone

from kittywatch.db import db


def today():
    return datetime.now(timezone.utc).date()


def make_watch(client, name="Misse", **setup):
    """Returns (owner's id, guard's id)."""
    response = client.post("/new", data={"cat_name": name, "timezone": "UTC"})
    assert response.status_code == 303
    owner = re.search(r"watch=([\w-]+)", response.location)[1]
    if setup:
        assert save(client, owner, cat_name=name, **setup).status_code == 303
    with db() as conn:
        row = conn.execute("SELECT id FROM watches WHERE owner_id = %s", (owner,)).fetchone()
    return owner, row["id"]


def save(client, owner, **data):
    return client.post(f"/edit?watch={owner}", data={"cat_name": "Misse", "timezone": "UTC", **data})


def two_visits(**extra):
    return {
        "starts_on": str(today()), "ends_on": str(today()),
        "time_row": ["1", "2"], "time-1-at": "08:00", "time-1-label": "Breakfast",
        "time-2-at": "18:00", "time-2-label": "Dinner",
        "task_row": ["1", "2"],
        "task-1-title": "Food", "task-1-kind": "fed", "task-1-repeats": "visit",
        "task-2-title": "Nail trim", "task-2-repeats": "date", "task-2-date": str(today()),
        **extra,
    }


def check_in(client, token, **data):
    data = {"guard_name": "Ann", "day": str(today()), **data}
    return client.post(f"/checkin?watch={token}", data=data)


def upload(client, token, data):
    return client.post(f"/photos?watch={token}", data=data, content_type="image/jpeg")


def ids(page, name):
    """The option or checkbox values in a page, by field."""
    if name == "visit":
        return re.findall(r'<option value="(\d+)"', page)
    return re.findall(r'name="task" value="(\d+)"', page)
