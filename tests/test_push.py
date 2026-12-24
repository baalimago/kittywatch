from datetime import datetime, timedelta, timezone

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

import main
from kittywatch import push, reminders
from kittywatch.db import db

from .helpers import check_in, ids, make_watch, two_visits, upload

BROWSER_KEY = "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4"
BROWSER_AUTH = "BTBZMqHH6r4Tts7J_aSIgg"


def private(text):
    return ec.derive_private_key(int.from_bytes(push.unb64(text), "big"), ec.SECP256R1())


def test_encryption_matches_the_example_in_rfc_8291():
    body = push.encrypt(
        b"When I grow up, I want to be a watermelon", BROWSER_KEY, BROWSER_AUTH,
        sender=private("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"),
        salt=push.unb64("DGv6ra1nlYgDCS1FRnbzlw"),
    )
    assert push.b64(body) == (
        "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6Tlz"
        "AC8wEqKK6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN"
    )


def test_vapid_signature():
    key = ec.generate_private_key(ec.SECP256R1())
    token = push.vapid_header(key, "https://fcm.googleapis.com/fcm/send/x").split("t=")[1]
    signed, signature = token.split(",")[0].rsplit(".", 1)
    raw = push.unb64(signature)
    der = encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big"))
    key.public_key().verify(der, signed.encode(), ec.ECDSA(hashes.SHA256()))


@pytest.mark.parametrize("endpoint", [
    "http://fcm.googleapis.com/x", "https://localhost/x", "https://169.254.169.254/x",
    "https://fcm.googleapis.com.evil.test/x", "https://evilpush.apple.com/x",
    "https://fcm.googleapis.com:8080/x", "https://a@fcm.googleapis.com/x", "nonsense",
])
def test_only_real_push_services(endpoint):
    assert push.valid_subscription("https://fcm.googleapis.com/x", BROWSER_KEY, BROWSER_AUTH)
    assert push.valid_subscription("https://web.push.apple.com/x", BROWSER_KEY, BROWSER_AUTH)
    assert not push.valid_subscription(endpoint, BROWSER_KEY, BROWSER_AUTH)


def subscribe(client, token):
    endpoint = f"https://fcm.googleapis.com/{token}"
    body = {"endpoint": endpoint, "keys": {"p256dh": BROWSER_KEY, "auth": BROWSER_AUTH}}
    assert client.post(f"/push?watch={token}", json=body).status_code == 201
    return endpoint


def run(now, watch):
    """Messages for one watch, as {token: [title]}, without sending anything."""
    with db() as conn:
        outbox = reminders.recipients(conn, reminders.collect(conn, now))
    got = {}
    for device, message in outbox:
        if device["watch_id"] == watch:
            got.setdefault(device["token"], []).append(message["title"])
    return got


def test_reminders_follow_the_cats_time_zone(client):
    # Noon in Tokyo, whatever the day is in UTC.
    owner, guard = make_watch(client, **two_visits(
        timezone="Asia/Tokyo", ends_on=str(datetime.now(timezone.utc).date() + timedelta(days=2))))
    subscribe(client, owner)
    subscribe(client, guard)
    with db() as conn:
        day = conn.execute("SELECT starts_on FROM stays WHERE watch_id = %s", (guard,)).fetchone()
    at_eight = datetime.combine(day["starts_on"], datetime.min.time(), timezone.utc) - timedelta(hours=1)

    assert run(at_eight - timedelta(minutes=1), guard) == {}
    assert run(at_eight, guard) == {guard: ["Time to visit Misse"]}
    assert run(at_eight + timedelta(minutes=5), guard) == {}
    late = run(at_eight + timedelta(hours=1), guard)
    assert late == {t: ["Nobody has checked in on Misse"] for t in (owner, guard)}
    assert run(at_eight + timedelta(hours=1), guard) == {}
    # The day before the stay and the day after it are quiet.
    assert run(at_eight - timedelta(days=1), guard) == {}
    assert run(at_eight + timedelta(days=3), guard) == {}


def test_no_reminder_once_checked_in_and_the_owner_hears(client, jpeg):
    owner, guard = make_watch(client, **two_visits())
    subscribe(client, owner)
    subscribe(client, guard)
    visit = ids(client.get(f"/?watch={guard}").text, "visit")[0]
    photo = upload(client, guard, jpeg()).json["id"]
    check_in(client, guard, visit=visit, photo=photo)
    with db() as conn:
        day = conn.execute("SELECT starts_on FROM stays WHERE watch_id = %s", (guard,)).fetchone()
    start = datetime.combine(day["starts_on"], datetime.min.time(), timezone.utc)
    assert run(start + timedelta(hours=8), guard) == {owner: ["Ann visited Misse"]}
    assert run(start + timedelta(hours=8), guard) == {}
    album = {t: ["Misse's album is ready"] for t in (owner, guard)}
    assert run(start + timedelta(days=1, hours=8), guard) == {}
    assert run(start + timedelta(days=1, hours=9), guard) == album
    assert run(start + timedelta(days=1, hours=9), guard) == {}


def test_the_job_drops_dead_devices(client, monkeypatch):
    owner, guard = make_watch(client)
    endpoint = subscribe(client, owner)
    check_in(client, guard, note="Hi")
    sent = []

    def send(_key, device, message):
        sent.append((device["endpoint"], message["body"]))
        return False

    monkeypatch.setattr(main.push, "send", send)
    assert client.post("/jobs/reminders").json == {"status": "ok"}
    assert (endpoint, "Hi") in sent
    with db() as conn:
        assert not conn.execute(
            "SELECT 1 FROM push_subscriptions WHERE endpoint = %s", (endpoint,)).fetchone()
