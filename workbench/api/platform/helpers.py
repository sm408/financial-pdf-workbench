"""Shared helpers for the /api/v1 platform router: slugs, ids, timestamps, ISO country maps."""

import hashlib
import re
from datetime import datetime, timezone
from fastapi import APIRouter


router = APIRouter(prefix="/api/v1")

ISO2 = {"united states": "us", "united states of america": "us", "usa": "us", "united kingdom": "gb", "uk": "gb", "india": "in", "china": "cn",
        "indonesia": "id", "france": "fr", "germany": "de", "japan": "jp", "canada": "ca", "australia": "au", "singapore": "sg", "switzerland": "ch"}
ISO3 = {"us": "usa", "gb": "gbr", "in": "ind", "cn": "chn", "id": "idn", "fr": "fra", "de": "deu", "jp": "jpn", "ca": "can", "au": "aus", "sg": "sgp", "ch": "che"}
STD = {"us": "US-GAAP"}
LANG = {"en": "english", "fr": "french", "de": "german", "id": "indonesian", "zh": "chinese", "ja": "japanese", "es": "spanish"}


def slug(s):
    """Lower-case, underscore-separated slug; None if empty."""
    s = re.sub(r"[^a-z0-9]+", "_", (s or "").lower()).strip("_")
    return s or None


def snake(s):        # CamelCase concept -> camel_case
    """CamelCase to snake_case slug."""
    return slug(re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", s or ""))


def now():
    """Current UTC time as an ISO-8601 string with milliseconds."""
    t = datetime.now(timezone.utc)
    return t.strftime("%Y-%m-%dT%H:%M:%S.") + f"{t.microsecond // 1000:03d}Z"


def iso(d):
    """'2025-12-31' -> '2025-12-31T00:00:00Z'"""
    return f"{d}T00:00:00Z" if d and re.fullmatch(r"\d{4}-\d{2}-\d{2}", d) else None


def oid(*parts):     # stable 24-hex id, like a Mongo ObjectId
    """Stable 24-hex id derived from the given parts (like a Mongo ObjectId)."""
    return hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest()[:24]


def ym(d):
    """'YYYY-MM-DD' to 'YYYYMM'; None if not a date."""
    return d[:4] + d[5:7] if d and re.match(r"\d{4}-\d{2}", d) else None
