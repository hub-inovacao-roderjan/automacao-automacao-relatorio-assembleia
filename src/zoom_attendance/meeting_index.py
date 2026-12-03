import sqlite3
from contextlib import closing, contextmanager
from dataclasses import astuple
from datetime import date
from pathlib import Path
from uuid import uuid4

from .meetings import LOCAL_ZONE, MeetingOccurrence, parse_timestamp
from .owner_catalog import normalize_name


class IndexChanged(ValueError):
    pass


class MeetingIndex:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS meetings (
                    scope TEXT, account_alias TEXT, meeting_id TEXT, uuid TEXT, topic TEXT,
                    start_time TEXT, host TEXT, company_code TEXT, local_day TEXT,
                    timestamp REAL, search_topic TEXT,
                    PRIMARY KEY (scope, account_alias, uuid)
                );
                CREATE INDEX IF NOT EXISTS meetings_order
                    ON meetings (scope, timestamp DESC, account_alias, uuid);
                CREATE TABLE IF NOT EXISTS windows (
                    scope TEXT, start_day TEXT, end_day TEXT,
                    PRIMARY KEY (scope, start_day)
                );
                CREATE TABLE IF NOT EXISTS revisions (scope TEXT PRIMARY KEY, value TEXT);
                CREATE TABLE IF NOT EXISTS report_headers (
                    key TEXT PRIMARY KEY, name TEXT NOT NULL, address TEXT NOT NULL, cep TEXT NOT NULL
                );
            """)

    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.row_factory = sqlite3.Row
            yield db

    def report_header(self, key):
        with self.connect() as db:
            row = db.execute("SELECT name, address, cep FROM report_headers WHERE key = ?", (key,)).fetchone()
            return dict(row) if row else None

    def save_report_header(self, key, header):
        with self.connect() as db:
            db.execute("INSERT OR REPLACE INTO report_headers VALUES (?, ?, ?, ?)",
                       (key, header["name"], header["address"], header["cep"]))

    def coverage(self, scope):
        with self.connect() as db:
            return dict(map(tuple, db.execute(
                "SELECT start_day, end_day FROM windows WHERE scope = ?", (scope,)
            )))

    def save(self, scope, end, meetings, *, start=None, update_company=True):
        rows = []
        for meeting, code in meetings:
            timestamp = parse_timestamp(meeting.start_time)
            rows.append((scope, *astuple(meeting), code,
                         timestamp.astimezone(LOCAL_ZONE).date().isoformat(),
                         timestamp.timestamp(), normalize_name(meeting.topic)))
        with self.connect() as db:
            company_code = "excluded.company_code" if update_company else "meetings.company_code"
            db.executemany(f"""
                INSERT INTO meetings VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (scope, account_alias, uuid) DO UPDATE SET
                    topic = excluded.topic, host = excluded.host, meeting_id = excluded.meeting_id,
                    start_time = excluded.start_time, timestamp = excluded.timestamp,
                    local_day = excluded.local_day, search_topic = excluded.search_topic,
                    company_code = {company_code}
                WHERE (meetings.topic, meetings.host, meetings.meeting_id, meetings.start_time, meetings.company_code)
                    IS NOT (excluded.topic, excluded.host, excluded.meeting_id, excluded.start_time, {company_code})
            """, rows)
            if db.total_changes:
                self.bump_revision(db, scope)
            if start is not None:
                db.execute("INSERT OR REPLACE INTO windows VALUES (?, ?, ?)", (scope, start.isoformat(), end.isoformat()))

    def refresh_company_codes(self, scope, resolve_code):
        with self.connect() as db:
            topics = db.execute("SELECT DISTINCT topic FROM meetings WHERE scope = ?", (scope,)).fetchall()
            updates = [(resolve_code(row["topic"]), scope, row["topic"]) for row in topics]
            db.executemany(
                "UPDATE meetings SET company_code = ? WHERE scope = ? AND topic = ? AND company_code IS NOT ?",
                ((*update, update[0]) for update in updates),
            )
            if db.total_changes:
                self.bump_revision(db, scope)

    @staticmethod
    def bump_revision(db, scope):
        db.execute("INSERT OR REPLACE INTO revisions VALUES (?, ?)", (scope, uuid4().hex))

    def prune(self, scope, earliest: date):
        with self.connect() as db:
            deleted = db.execute("DELETE FROM meetings WHERE scope = ? AND local_day < ?", (scope, earliest.isoformat()))
            if deleted.rowcount:
                self.bump_revision(db, scope)
            db.execute("DELETE FROM windows WHERE scope = ? AND end_day < ?", (scope, earliest.isoformat()))

    def page(self, scope, filters, page, size, revision=None, *, ascending=False):
        clauses, parameters = ["scope = ?"], [scope]
        for key, condition in (
            ("topic", "instr(search_topic, ?) > 0"), ("meeting_id", "meeting_id = ?"),
            ("company_code", "company_code = ?"), ("start", "local_day >= ?"), ("end", "local_day <= ?"),
        ):
            if filters.get(key):
                clauses.append(condition)
                parameters.append(normalize_name(filters[key]) if key == "topic" else filters[key])
        facet_where = " AND ".join(clauses)
        facet_parameters = tuple(parameters)
        if filters.get("email"):
            clauses.append("lower(trim(host)) = ?")
            parameters.append(filters["email"].lower())
        where = " AND ".join(clauses)
        direction = "ASC" if ascending else "DESC"
        with self.connect() as db:
            db.execute("BEGIN")
            current = db.execute("SELECT value FROM revisions WHERE scope = ?", (scope,)).fetchone()
            version = current["value"] if current else "empty"
            if revision and revision != version:
                raise IndexChanged
            emails = db.execute(f"""
                SELECT DISTINCT lower(trim(host)) AS email FROM meetings
                WHERE {facet_where} AND instr(trim(host), '@') > 1
                ORDER BY email
            """, facet_parameters)
            email_options = [row["email"] for row in emails]
            total = db.execute(f"SELECT COUNT(*) FROM meetings WHERE {where}", parameters).fetchone()[0]
            pages = (total + size - 1) // size
            page = min(page, max(1, pages))
            rows = db.execute(f"""
                SELECT account_alias, uuid, meeting_id, topic, start_time, host, company_code
                FROM meetings WHERE {where}
                ORDER BY timestamp {direction}, account_alias, uuid LIMIT ? OFFSET ?
            """, (*parameters, size, (page - 1) * size))
            return {
                "meetings": [dict(row) for row in rows], "page": page, "page_size": size,
                "total": total, "pages": pages, "emails": email_options, "count": min(size, max(0, total - (page - 1) * size)),
                "has_previous": page > 1, "has_next": page < pages, "revision": version,
            }

    def get(self, scope, alias, uuid):
        with self.connect() as db:
            row = db.execute("""
                SELECT account_alias, meeting_id, uuid, topic, start_time, host
                FROM meetings WHERE scope = ? AND account_alias = ? AND uuid = ?
            """, (scope, alias, uuid)).fetchone()
            return MeetingOccurrence(**dict(row)) if row else None
