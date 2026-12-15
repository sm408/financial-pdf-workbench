"""Persistent ingest settings, including the required SEC contact (User-Agent)."""

import os
import re
import threading
from workbench.core import db


KINDS = ["annual", "interim", "earnings-release", "proxy", "presentation", "sustainability", "other"]
FORM_KIND = {"10-K": "annual", "10-K405": "annual", "10-KT": "annual", "20-F": "annual", "40-F": "annual", "ARS": "annual", "10-K/A": "annual", "10-Q": "interim", "10-Q/A": "interim", "DEF 14A": "proxy"}
_last = [0.0]
_lock = threading.Lock()


def setting(key, default=None):
    """Read a persisted setting."""
    r = db.q("SELECT value FROM settings WHERE key=?", (key,))
    return r[0]["value"] if r else default


def set_setting(key, value):
    """Persist a setting."""
    db.ex("INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)", (key, value))


def sec_ua():
    """Configured SEC User-Agent if it contains an e-mail address, else None."""
    ua = setting("sec_user_agent") or os.environ.get("SEC_USER_AGENT") or ""
    return ua if re.search(r"\S+@\S+\.\S+", ua) else None


class NeedContact(Exception):
    """Raised when an SEC call is attempted without a contact."""
    pass
