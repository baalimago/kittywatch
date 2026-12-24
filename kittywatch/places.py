"""Where the cat lives, and whether a guard has arrived there.

Homes are kept rounded to three decimals, about a block. That is enough to tell
that somebody has arrived, and says less about where the owner lives. A guard's
position is compared and then forgotten: it is never stored or logged.
"""

import math
import re

NEAR_METRES = 300
DECIMALS = 3
EARTH_RADIUS = 6_371_000

_NUMBER = r"([+-]?\d{1,3}(?:\.\d+)?)\s*°?\s*"
_PAIR = re.compile(rf"\(?\s*{_NUMBER}([NS]?)\s*[,;\s]\s*{_NUMBER}([EW]?)\s*\)?", re.I | re.ASCII)


def valid(lat, lng):
    # NaN fails both comparisons.
    return abs(lat) <= 90 and abs(lng) <= 180


def parse(text):
    """Reads coordinates the way map apps copy them, such as `59.329, 18.069` or
    `59.329° N, 18.069° E`. Returns them rounded, or None."""
    match = _PAIR.fullmatch(text.strip())
    if not match:
        return None
    lat, north_south, lng, east_west = match.groups()
    lat = float(lat) * (-1 if north_south.upper() == "S" else 1)
    lng = float(lng) * (-1 if east_west.upper() == "W" else 1)
    return (round(lat, DECIMALS), round(lng, DECIMALS)) if valid(lat, lng) else None


def show(lat, lng):
    return "" if lat is None else f"{lat:.{DECIMALS}f}, {lng:.{DECIMALS}f}"


def metres_between(lat1, lng1, lat2, lng2):
    lat1, lng1, lat2, lng2 = map(math.radians, (lat1, lng1, lat2, lng2))
    half = (math.sin((lat2 - lat1) / 2) ** 2
            + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2)
    return 2 * EARTH_RADIUS * math.asin(min(1, math.sqrt(half)))


def is_near(watch, lat, lng):
    return metres_between(watch["home_lat"], watch["home_lng"], lat, lng) <= NEAR_METRES
