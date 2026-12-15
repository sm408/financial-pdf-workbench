"""Global search and dashboard numbers over every parsed document.

index_doc(doc_id, structured_doc) keeps one row per statement line (label, second-language label, concept, path, figures) in SQLite with an FTS5
index, plus one row per table with its validation score. search(q) finds lines/tables/documents; stats() feeds the dashboard.
"""
import json
import re

from workbench.core import db

SCHEMA = """
CREATE TABLE IF NOT EXISTS fin_tables(
  doc TEXT NOT NULL, table_id TEXT NOT NULL, statement TEXT, title TEXT, pages TEXT, nrows INTEGER, score REAL, passed INTEGER, failed INTEGER, periods TEXT,
  PRIMARY KEY(doc, table_id));
CREATE TABLE IF NOT EXISTS fin_rows(
  id INTEGER PRIMARY KEY AUTOINCREMENT, doc TEXT NOT NULL, table_id TEXT NOT NULL, row_id TEXT, statement TEXT, page INTEGER, label TEXT, label_alt TEXT,
  concept TEXT, kind TEXT, level INTEGER, path TEXT, vals TEXT);
CREATE INDEX IF NOT EXISTS fin_rows_doc ON fin_rows(doc);
CREATE VIRTUAL TABLE IF NOT EXISTS fin_fts USING fts5(label, label_alt, concept, path, tokenize='unicode61 remove_diacritics 2');
"""
_ready = False


def _init():
    global _ready
    if not _ready:
        with db._lock:
            db._conn.executescript(SCHEMA)
            db._conn.commit()
        _ready = True


def index_doc(doc_id, d):
    """Replace the document's rows in the index with those of the structured document `d` (finance-json/1)."""
    _init()
    with db._lock:
        c = db._conn
        ids = [r[0] for r in c.execute("SELECT id FROM fin_rows WHERE doc=?", (doc_id,))]
        c.executemany("DELETE FROM fin_fts WHERE rowid=?", [(i,) for i in ids])
        c.execute("DELETE FROM fin_rows WHERE doc=?", (doc_id,))
        c.execute("DELETE FROM fin_tables WHERE doc=?", (doc_id,))
        for t in d["tables"]:
            q = t.get("quality") or {}
            c.execute("INSERT OR REPLACE INTO fin_tables VALUES(?,?,?,?,?,?,?,?,?,?)",
                      (doc_id, t["table_id"], t["statement"], t.get("title") or "", json.dumps(t.get("pages") or [t.get("page")]), len(t["rows"]), q.get("score"),
                       q.get("checks_passed") or 0, q.get("checks_failed") or 0, json.dumps([p["key"] for p in t.get("periods", [])])))
            for r in t["rows"]:
                if not r.get("label") and not r["values"]:
                    continue
                cur = c.execute("INSERT INTO fin_rows(doc,table_id,row_id,statement,page,label,label_alt,concept,kind,level,path,vals) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                                (doc_id, t["table_id"], r["row_id"], t["statement"], r.get("page") or t.get("page"), r["label"], r.get("label_alt") or "", r.get("concept") or "",
                                 r["kind"], r["level"], " > ".join(r["path"]), json.dumps(r["values"])))
                c.execute("INSERT INTO fin_fts(rowid,label,label_alt,concept,path) VALUES(?,?,?,?,?)",
                          (cur.lastrowid, r["label"], r.get("label_alt") or "", r.get("concept") or "", " ".join(r["path"][:-1])))
        c.commit()


def drop_doc(doc_id):
    """Remove a document's rows from the search index."""
    _init()
    with db._lock:
        ids = [r[0] for r in db._conn.execute("SELECT id FROM fin_rows WHERE doc=?", (doc_id,))]
        db._conn.executemany("DELETE FROM fin_fts WHERE rowid=?", [(i,) for i in ids])
        db._conn.execute("DELETE FROM fin_rows WHERE doc=?", (doc_id,))
        db._conn.execute("DELETE FROM fin_tables WHERE doc=?", (doc_id,))
        db._conn.commit()


def _fts_query(text):
    words = re.findall(r"[\w]+", text, re.U)
    return " ".join(f'"{w}"*' for w in words[:8])


def search(text, statement="", entity="", limit=40):
    """Full-text search over finance rows, optionally filtered by statement or entity."""
    _init()
    text = (text or "").strip()
    if not text:
        return {"rows": [], "tables": [], "documents": []}
    args, where = [_fts_query(text)], ""
    if statement:
        where += " AND r.statement=?"
        args.append(statement)
    if entity:
        where += " AND d.entity=?"
        args.append(entity)
    rows = db.q(f"""SELECT r.doc, d.filename, d.entity, d.fiscal_year, r.table_id, r.statement, r.page, r.row_id, r.label, r.label_alt, r.concept, r.kind, r.path, r.vals,
                           bm25(fin_fts, 5.0, 3.0, 1.0, 0.5) AS rank
                    FROM fin_fts JOIN fin_rows r ON r.id = fin_fts.rowid JOIN documents d ON d.id = r.doc
                    WHERE fin_fts MATCH ?{where} ORDER BY rank LIMIT ?""", (*args, limit))
    for r in rows:
        r["values"] = json.loads(r.pop("vals") or "{}")
        r.pop("rank", None)
    like = f"%{text}%"
    tables = db.q("""SELECT t.doc, d.filename, d.entity, d.fiscal_year, t.table_id, t.statement, t.title, t.pages, t.score FROM fin_tables t JOIN documents d ON d.id = t.doc
                     WHERE t.table_id LIKE ? OR t.title LIKE ? ORDER BY t.score IS NULL, t.score DESC LIMIT 12""", (like, like))
    docs = db.q("SELECT id, filename, entity, fiscal_year, status FROM documents WHERE filename LIKE ? OR entity LIKE ? LIMIT 12", (like, like))
    return {"rows": rows, "tables": tables, "documents": docs}


def stats():
    """Dashboard statistics: documents, statements, validation score, weak tables."""
    _init()
    one = lambda sql, a=(): (db.q(sql, a) or [{}])[0]
    docs = one("SELECT COUNT(*) n, SUM(CASE WHEN status='done' THEN 1 ELSE 0 END) done, SUM(CASE WHEN status IN ('queued','parsing') THEN 1 ELSE 0 END) active, "
               "SUM(CASE WHEN status='error' THEN 1 ELSE 0 END) errors, SUM(pages) pages FROM documents")
    tab = one("SELECT COUNT(*) n, SUM(passed) passed, SUM(failed) failed, AVG(score) score FROM fin_tables WHERE statement!='table'")
    by_state = db.q("SELECT statement, COUNT(*) n, AVG(score) score FROM fin_tables WHERE statement!='table' GROUP BY statement")
    weak = db.q("""SELECT t.doc, d.filename, d.entity, t.table_id, t.statement, t.score, t.failed, t.pages FROM fin_tables t JOIN documents d ON d.id=t.doc
                   WHERE t.statement!='table' AND t.failed>0 ORDER BY t.failed DESC LIMIT 8""")
    recent = db.q("SELECT id, filename, entity, fiscal_year, status, pages, tables, finished FROM documents ORDER BY COALESCE(finished, created) DESC LIMIT 8")
    ents = one("SELECT COUNT(DISTINCT entity) n FROM documents WHERE entity IS NOT NULL AND entity!=''")
    cat = db.q("SELECT status, COUNT(*) n FROM catalog GROUP BY status")
    return {"documents": docs, "statements": tab, "by_statement": by_state, "weak_tables": weak, "recent": recent, "entities": ents.get("n", 0),
            "catalog": {c["status"]: c["n"] for c in cat}}


def reindex_all(builder):
    """builder(doc_id) -> structured doc. Rebuild the index for every parsed document."""
    n = 0
    for r in db.q("SELECT id FROM documents WHERE status='done'"):
        try:
            index_doc(r["id"], builder(r["id"]))
            n += 1
        except Exception as e:
            db.log(f"search index failed for {r['id']}: {e}", "warn")
    return n
