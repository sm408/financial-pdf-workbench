"""SQLite store: workspaces, documents, event/log history."""
import os
import sqlite3
import threading
import time

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DATA = os.path.join(HERE, "data")
FILES = os.path.join(DATA, "files")
RESULTS = os.path.join(DATA, "results")
CACHE = os.path.join(DATA, "cache")
for d in (FILES, RESULTS, CACHE):
    os.makedirs(d, exist_ok=True)

_lock = threading.RLock()
_conn = sqlite3.connect(os.path.join(DATA, "app.db"), check_same_thread=False)
_conn.row_factory = sqlite3.Row

SCHEMA = """
CREATE TABLE IF NOT EXISTS workspaces(
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE NOT NULL, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS documents(
  id TEXT PRIMARY KEY, ws INTEGER NOT NULL, folder TEXT NOT NULL DEFAULT '', filename TEXT NOT NULL,
  size INTEGER, status TEXT NOT NULL, pages INTEGER DEFAULT 0, done_pages INTEGER DEFAULT 0,
  tables INTEGER DEFAULT 0, images INTEGER DEFAULT 0, texts INTEGER DEFAULT 0, error TEXT,
  engine TEXT DEFAULT 'fast', created REAL, started REAL, finished REAL);
CREATE INDEX IF NOT EXISTS doc_ws ON documents(ws);
CREATE TABLE IF NOT EXISTS versions(
  id INTEGER PRIMARY KEY AUTOINCREMENT, doc TEXT NOT NULL, ts REAL NOT NULL, note TEXT, size INTEGER, path TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ver_doc ON versions(doc);
CREATE TABLE IF NOT EXISTS corrections(
  id INTEGER PRIMARY KEY AUTOINCREMENT, doc TEXT NOT NULL, ts REAL NOT NULL, op TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1);
CREATE INDEX IF NOT EXISTS corr_doc ON corrections(doc);
CREATE TABLE IF NOT EXISTS entity_alias(alias TEXT PRIMARY KEY, entity TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS catalog(
  id INTEGER PRIMARY KEY AUTOINCREMENT, entity TEXT NOT NULL, kind TEXT NOT NULL, fiscal_year INTEGER, period_end TEXT, filed TEXT, title TEXT,
  url TEXT NOT NULL, source TEXT NOT NULL, form TEXT, status TEXT NOT NULL DEFAULT 'found', doc_id TEXT, error TEXT, found_ts REAL, updated_ts REAL,
  UNIQUE(entity, url));
CREATE TABLE IF NOT EXISTS ingest_jobs(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ticker TEXT, status TEXT, step TEXT, found INTEGER DEFAULT 0, downloaded INTEGER DEFAULT 0, failed INTEGER DEFAULT 0,
  params TEXT, started REAL, finished REAL, error TEXT);
CREATE TABLE IF NOT EXISTS layout_overrides(
  doc TEXT NOT NULL, page INTEGER NOT NULL, spec TEXT NOT NULL, ts REAL, PRIMARY KEY(doc, page));
CREATE TABLE IF NOT EXISTS logs(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, kind TEXT NOT NULL, level TEXT NOT NULL,
  doc TEXT, ws INTEGER, msg TEXT NOT NULL);
"""


def q(sql, args=()):
    """Run a SELECT and return rows as dicts."""
    with _lock:
        return [dict(r) for r in _conn.execute(sql, args).fetchall()]


def ex(sql, args=()):
    """Run a write statement, commit, and return the new row id."""
    with _lock:
        cur = _conn.execute(sql, args)
        _conn.commit()
        return cur.lastrowid


def log(msg, level="info", kind="log", doc=None, ws=None, page=None, stage=None):
    """Append an entry to the activity log. `page`/`stage` (processing, ocr, text, image, table, parsed, ...) make it filterable."""
    ex("INSERT INTO logs(ts,kind,level,doc,ws,msg,page,stage) VALUES(?,?,?,?,?,?,?,?)", (time.time(), kind, level, doc, ws, msg, page, stage))


def log_many(rows):
    """Append many log entries in one transaction. Each row: (msg, level, doc, ws, page, stage)."""
    now = time.time()
    with _lock:
        _conn.executemany("INSERT INTO logs(ts,kind,level,doc,ws,msg,page,stage) VALUES(?,'log',?,?,?,?,?,?)",
                          [(now, lv, doc, ws, msg, pg, st) for msg, lv, doc, ws, pg, st in rows])
        _conn.commit()


def init():
    """Create the database schema if it does not exist."""
    with _lock:
        _conn.executescript(SCHEMA)
        _conn.commit()
    cols = {r["name"] for r in q("PRAGMA table_info(documents)")}
    lcols = {r["name"] for r in q("PRAGMA table_info(logs)")}
    for col, typ in (("page", "INTEGER"), ("stage", "TEXT")):
        if col not in lcols:
            ex(f"ALTER TABLE logs ADD COLUMN {col} {typ}")
    ex("CREATE INDEX IF NOT EXISTS logs_ts ON logs(ts)")
    ex("CREATE INDEX IF NOT EXISTS logs_doc ON logs(doc)")
    if "confidence" not in cols:
        ex("ALTER TABLE documents ADD COLUMN confidence REAL")
    if "ocr_lang" not in cols:
        ex("ALTER TABLE documents ADD COLUMN ocr_lang TEXT DEFAULT 'eng'")
    for col, typ in (("entity_src", "TEXT"), ("entity", "TEXT"), ("fiscal_year", "INTEGER"), ("period_end", "TEXT"), ("report_type", "TEXT")):
        if col not in cols:
            ex(f"ALTER TABLE documents ADD COLUMN {col} {typ}")
    if not q("SELECT id FROM workspaces"):
        ex("INSERT INTO workspaces(name,created) VALUES('Default',?)", (time.time(),))
