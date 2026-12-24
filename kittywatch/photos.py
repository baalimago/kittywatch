"""Turning uploads into clean JPEGs, and keeping them in blob storage.

On Wasmer the storage is a volume, mounted at PHOTO_DIR. Everything that knows
about files is in this module, so another store only has to replace `store`,
`open_photo`, `remove` and `check_storage`.
"""

import io
import os
import threading
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_UPLOAD = 15 * 1024 * 1024
# Pixels, by variant. `thumb` is for lists, `full` for the album and downloads.
SIZES = {"full": 2048, "thumb": 640}
MAX_PIXELS = 60_000_000
# A decoded photo can take 180 MB, and app.yaml limits the app's memory.
_decoding = threading.Semaphore(2)


class BadPhoto(Exception):
    pass


def photo_dir():
    return Path(os.environ.get("PHOTO_DIR", "data/photos"))


def _path(photo_id, variant):
    return photo_dir() / photo_id[:2] / f"{photo_id}.{variant}.jpg"


def process(data):
    with _decoding:
        return _process(data)


def _process(data):
    """Make the variants. Returns ({variant: jpeg bytes}, width, height).

    Re-encoding drops all metadata, such as the GPS position of someone's home.
    """
    try:
        # Formats are limited to keep Pillow's rarer decoders out of reach.
        image = Image.open(io.BytesIO(data), formats=("JPEG", "PNG", "WEBP"))
        if image.width * image.height > MAX_PIXELS:
            raise BadPhoto
        # Lets the JPEG decoder skip detail that the resize would throw away.
        image.draft("RGB", (SIZES["full"], SIZES["full"]))
        profile = image.info.get("icc_profile")
        image = ImageOps.exif_transpose(image).convert("RGB")
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError,
            Image.DecompressionBombError) as error:
        raise BadPhoto from error
    size = None
    variants = {}
    for variant, limit in SIZES.items():  # largest first
        image.thumbnail((limit, limit), Image.Resampling.LANCZOS)
        size = size or image.size
        out = io.BytesIO()
        image.save(out, "JPEG", quality=84, progressive=True, icc_profile=profile)
        variants[variant] = out.getvalue()
    return variants, *size


def store(photo_id, variants):
    for variant, data in variants.items():
        path = _path(photo_id, variant)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def open_photo(photo_id, variant):
    return _path(photo_id, variant).open("rb")


def remove(photo_ids):
    for photo_id in photo_ids:
        for variant in SIZES:
            _path(photo_id, variant).unlink(missing_ok=True)


def check_storage():
    """Raises OSError when photos can't be saved."""
    probe = photo_dir() / f".probe-{os.urandom(6).hex()}"
    probe.parent.mkdir(parents=True, exist_ok=True)
    probe.write_bytes(b"ok")
    probe.unlink()
