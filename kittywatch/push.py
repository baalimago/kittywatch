"""Web Push: encrypts a message for one browser and hands it to its push service.

Follows RFC 8291 (encryption), RFC 8188 (its framing) and RFC 8292 (VAPID).
Written out here because pywebpush needs packages that Wasmer has no build of.
"""

import base64
import json
import logging
import os
import ssl
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

import certifi
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

log = logging.getLogger("kittywatch.push")

# Browsers pick the endpoint and we send requests to it, so only the push
# services of real browsers are accepted, never an arbitrary address.
PUSH_HOSTS = (
    "fcm.googleapis.com",
    ".push.services.mozilla.com",
    ".push.apple.com",
    ".notify.windows.com",
)
CONTACT = "https://github.com/baalimago/kittywatch"
TTL = 3 * 60 * 60
RECORD_SIZE = 4096


def b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def valid_subscription(endpoint, p256dh, auth):
    try:
        url = urlsplit(endpoint)
        host = url.hostname or ""
        if url.scheme != "https" or url.port not in (None, 443) or url.username:
            return False
        if not any(host == h or (h[0] == "." and host.endswith(h)) for h in PUSH_HOSTS):
            return False
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), unb64(p256dh))
        return len(unb64(auth)) == 16
    except ValueError:
        return False


def _raw_public(key):
    return key.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )


_server_key = None


def server_key(conn):
    """The app's own signing key, made on first use and kept in the database."""
    global _server_key
    if _server_key is None:
        fresh = ec.generate_private_key(ec.SECP256R1()).private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ).decode()
        conn.execute(
            "INSERT INTO settings VALUES ('vapid_key', %s) ON CONFLICT DO NOTHING", (fresh,)
        )
        row = conn.execute("SELECT value FROM settings WHERE key = 'vapid_key'").fetchone()
        conn.commit()
        _server_key = serialization.load_pem_private_key(row["value"].encode(), None)
    return _server_key


def public_key(conn):
    return b64(_raw_public(server_key(conn)))


def _hkdf(salt, secret, info, length):
    return HKDF(hashes.SHA256(), length, salt, info).derive(secret)


def encrypt(message, p256dh, auth, sender=None, salt=None):
    sender = sender or ec.generate_private_key(ec.SECP256R1())
    salt = salt or os.urandom(16)
    receiver_raw, sender_raw = unb64(p256dh), _raw_public(sender)
    receiver = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), receiver_raw)
    shared = sender.exchange(ec.ECDH(), receiver)
    secret = _hkdf(unb64(auth), shared, b"WebPush: info\0" + receiver_raw + sender_raw, 32)
    key = _hkdf(salt, secret, b"Content-Encoding: aes128gcm\0", 16)
    nonce = _hkdf(salt, secret, b"Content-Encoding: nonce\0", 12)
    header = salt + RECORD_SIZE.to_bytes(4, "big") + bytes([len(sender_raw)]) + sender_raw
    return header + AESGCM(key).encrypt(nonce, message + b"\x02", None)


def vapid_header(key, endpoint):
    url = urlsplit(endpoint)
    claims = {
        "aud": f"{url.scheme}://{url.netloc}",
        "exp": int(time.time()) + 12 * 60 * 60,
        "sub": CONTACT,
    }
    signed = ".".join(
        b64(json.dumps(part, separators=(",", ":")).encode())
        for part in ({"typ": "JWT", "alg": "ES256"}, claims)
    )
    r, s = decode_dss_signature(key.sign(signed.encode(), ec.ECDSA(hashes.SHA256())))
    signature = b64(r.to_bytes(32, "big") + s.to_bytes(32, "big"))
    return f"vapid t={signed}.{signature}, k={b64(_raw_public(key))}"


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


_opener = urllib.request.build_opener(
    urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=certifi.where())),
    _NoRedirects,
)


def send(key, subscription, message):
    """Deliver one message. Returns False when the subscription no longer exists."""
    request = urllib.request.Request(
        subscription["endpoint"],
        data=encrypt(json.dumps(message).encode(), subscription["p256dh"], subscription["auth"]),
        headers={
            "Authorization": vapid_header(key, subscription["endpoint"]),
            "Content-Encoding": "aes128gcm",
            "Content-Type": "application/octet-stream",
            "TTL": str(TTL),
            "Urgency": "high",
        },
        method="POST",
    )
    host = urlsplit(subscription["endpoint"]).hostname  # the rest of the URL is a secret
    for _attempt in range(2):
        try:
            with _opener.open(request, timeout=8):
                return True
        except urllib.error.HTTPError as error:
            if error.code in (404, 410):
                return False
            log.warning("%s answered %s", host, error.code)
            if error.code < 500:
                return True
        except OSError as error:
            log.warning("%s: %s", host, error)
    return True
