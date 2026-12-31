"""SQLite library. A single connection belongs to the desktop controller."""

import json
import sqlite3
import time
from dataclasses import asdict, fields, replace
from datetime import UTC, datetime
from pathlib import Path

from .accounts import CHESS, LICHESS, PLATFORMS, account
from .archive import Cache, Download, endpoint
from .engine import Evaluation, Profile
from .game import CATEGORIES, SCORES, Entry, side_of, time_label
from .grading import CLASSIC, RULES, valid_score
from .migration import MEMBERSHIP, upgrade

SCHEMA_VERSION = 106
SCHEMA = """
PRAGMA foreign_keys=ON;
PRAGMA journal_mode=WAL;
BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS settings (
    name TEXT PRIMARY KEY, value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS responses (
    url TEXT PRIMARY KEY, validators TEXT NOT NULL, months TEXT, skipped INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS profiles (
    player TEXT PRIMARY KEY, data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS games (
    id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT UNIQUE NOT NULL, uuid TEXT NOT NULL,
    pgn TEXT NOT NULL, white TEXT NOT NULL, black TEXT NOT NULL, result TEXT NOT NULL,
    end_time INTEGER NOT NULL, control TEXT, category TEXT,
    white_rating TEXT, black_rating TEXT, white_result TEXT, black_result TEXT,
    rated INTEGER, owner TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS game_uuid ON games(uuid) WHERE uuid != '';
CREATE INDEX IF NOT EXISTS played ON games(end_time DESC);
CREATE TABLE IF NOT EXISTS lichess_sync (
    player TEXT NOT NULL, month TEXT NOT NULL, checked INTEGER NOT NULL,
    PRIMARY KEY (player, month)
);
CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY, game_id INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
    history TEXT NOT NULL, profile_key TEXT NOT NULL, profile TEXT NOT NULL, updated INTEGER NOT NULL,
    status TEXT NOT NULL, total INTEGER NOT NULL,
    UNIQUE (game_id, history, profile_key)
);
CREATE TABLE IF NOT EXISTS positions (
    report_id INTEGER NOT NULL REFERENCES reports(id) ON DELETE CASCADE,
    ply INTEGER NOT NULL, evaluation TEXT NOT NULL,
    PRIMARY KEY (report_id, ply)
);
CREATE TABLE IF NOT EXISTS move_checks (
    report_id INTEGER NOT NULL REFERENCES reports(id) ON DELETE CASCADE,
    ply INTEGER NOT NULL, source TEXT NOT NULL, profile_key TEXT NOT NULL,
    profile TEXT NOT NULL, searches TEXT NOT NULL,
    PRIMARY KEY (report_id, ply, profile_key)
);
CREATE TABLE IF NOT EXISTS game_refs (
    ref TEXT PRIMARY KEY, game_id INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS refs_game ON game_refs(game_id);
CREATE TABLE IF NOT EXISTS originals (
    game_id INTEGER PRIMARY KEY REFERENCES games(id) ON DELETE CASCADE,
    pgn TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS studies (
    game_id INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
    history TEXT NOT NULL, tree TEXT NOT NULL, PRIMARY KEY (game_id, history)
);
CREATE TABLE IF NOT EXISTS probes (
    game_id INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
    route TEXT NOT NULL, profile_key TEXT NOT NULL, profile TEXT NOT NULL,
    lines TEXT NOT NULL, updated INTEGER NOT NULL,
    PRIMARY KEY (game_id, route, profile_key)
);
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT, game_id INTEGER UNIQUE NOT NULL REFERENCES games(id) ON DELETE CASCADE,
    path TEXT NOT NULL, budget TEXT NOT NULL, state TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '',
    report_id INTEGER REFERENCES reports(id) ON DELETE SET NULL, profile_key TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS player_sides (
    game_id INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE, player TEXT NOT NULL,
    side TEXT NOT NULL CHECK(side IN ('w','b')), PRIMARY KEY (game_id,player)
);
CREATE TABLE IF NOT EXISTS game_index (
    game_id INTEGER PRIMARY KEY REFERENCES games(id) ON DELETE CASCADE,
    digest TEXT NOT NULL, history TEXT NOT NULL, data BLOB NOT NULL
);
CREATE INDEX IF NOT EXISTS profile_reports ON reports(profile_key,status,game_id);
CREATE INDEX IF NOT EXISTS tasks_by_state ON tasks(state,id);

"""
ENTRY_FIELDS = tuple(field.name for field in fields(Entry))


def format_date(stamp: int, detailed=False) -> str:
    if not stamp:
        return ""
    try:
        return datetime.fromtimestamp(stamp, UTC).astimezone().strftime("%d.%m.%Y %H:%M" if detailed else "%d.%m.%y")
    except (ValueError, OverflowError, OSError):
        return ""


def summary(row, username=""):
    side = side_of(username or row["owner"], row["white"], row["black"])
    opponent = {"w": row["black"], "b": row["white"]}.get(side)
    return {
        "platform": row["platform"], "site": PLATFORMS[row["platform"]],
        "id": row["id"], "white": row["white"], "black": row["black"],
        "name": opponent or f'{row["white"]} — {row["black"]}', "side": side,
        "score": SCORES.get(row["result"], ""), "date": format_date(row["end_time"]),
        "fullDate": format_date(row["end_time"], True),
        "time": time_label(row["control"]), "category": CATEGORIES.get(row["category"], ""),
        "reviewed": bool(row["reviewed"]), "owner": username or row["owner"]
    }


def copy_database(source, target):
    """Bound retries on a busy source and remove only a file we created ourselves."""
    target.touch(mode=0o600, exist_ok=False)
    deadline = time.monotonic() + 10

    def progress(status, remaining, total):
        if status in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED) and time.monotonic() > deadline:
            raise sqlite3.OperationalError("Библиотека занята. Не удалось завершить копирование.")

    try:
        copy = sqlite3.connect(target)
        try:
            source.backup(copy, pages=512, progress=progress)
            if copy.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise sqlite3.DatabaseError("Проверка резервной копии не пройдена.")
        finally:
            copy.close()
    except Exception:
        target.unlink(missing_ok=True)
        raise


class Library:
    def __init__(self, path: Path | str):
        self.path = None if str(path) == ":memory:" else Path(path)
        self.lock = None
        self.db = sqlite3.connect(path)
        self.db.execute("PRAGMA trusted_schema=OFF")
        self.db.row_factory = sqlite3.Row
        self.migration_backup = None
        try:
            version = self.db.execute("PRAGMA user_version").fetchone()[0]
            if version > SCHEMA_VERSION:
                raise ValueError("Эта библиотека создана в более новой версии ChessAnalyze. Откройте её в той же или более поздней версии.")
            existing = self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='games'")
            if version < SCHEMA_VERSION and existing.fetchone():
                self.migration_backup = self.backup("before-1.6")
            self.db.executescript(SCHEMA)
            with self.db:
                self.db.execute(MEMBERSHIP)
                if version < SCHEMA_VERSION:
                    upgrade(self.db, ENTRY_FIELDS)
                    self.db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
        except Exception:
            self.db.close()
            raise

    def backup(self, label="backup") -> Path:
        if self.path is None:
            raise ValueError("Библиотека открыта в памяти.")
        stamp = datetime.now(UTC).astimezone().strftime("%Y%m%d-%H%M%S-%f")
        target = self.path.with_name(f"{self.path.stem}.{label}-{stamp}.sqlite3")
        copy_database(self.db, target)
        return target

    def study(self, game_id, history):
        row = self.db.execute("SELECT tree FROM studies WHERE game_id=? AND history=?", (game_id, history))
        item = row.fetchone()
        return json.loads(item[0]) if item else {}

    def save_study(self, game_id, history, tree):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO studies VALUES(?,?,?)",
                            (game_id, history, json.dumps(tree, separators=(",", ":"))))

    def probe(self, game_id, route, key):
        row = self.db.execute("SELECT lines FROM probes WHERE game_id=? AND route=? AND profile_key=?",
                              (game_id, route, key)).fetchone()
        return [Evaluation.from_dict(item) for item in json.loads(row[0])] if row else []

    def probe_profiles(self, game_id, route):
        rows = self.db.execute("""SELECT profile_key,profile FROM probes
                    WHERE game_id=? AND route=? ORDER BY updated DESC""", (game_id, route))
        items = []
        for key, raw in rows:
            profile = json.loads(raw)
            b = profile["budget"]
            amount = f'{b["nodes"]:,}'.replace(",", " ")
            label = (f'{profile["name"]} · {amount} узл. · {b["threads"]} пот. · '
                     f'{b["hash_mb"]} МиБ · {key[:6]}')
            items.append({"key": key, "label": label, "name": profile["name"], "budget": b})
        return items

    def save_probe(self, game_id, route, profile, lines):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO probes VALUES(?,?,?,?,?,?)",
                            (game_id, route, profile.key, profile.as_json(),
                             json.dumps([asdict(line) for line in lines]), time.time_ns()))

    def close(self):
        self.db.close()
        if self.lock:
            self.lock.unlock()
            self.lock = None

    @property
    def grading_rules(self):
        return RULES if self.setting("grading_v2", False) is True else CLASSIC

    def setting(self, name, default=None):
        row = self.db.execute("SELECT value FROM settings WHERE name=?", (name,)).fetchone()
        return json.loads(row[0]) if row else default

    def change(self, **values):
        with self.db:
            self._write_settings(**values)

    def _write_settings(self, **values):
        self.db.executemany("INSERT OR REPLACE INTO settings VALUES(?, ?)",
                            [(k, json.dumps(v, ensure_ascii=False)) for k, v in values.items()])

    def cache(self, url):
        row = self.db.execute("SELECT validators,skipped FROM responses WHERE url=?", (url,)).fetchone()
        if not row:
            return Cache()
        saved = Cache(**json.loads(row["validators"]))
        # An older parser could reject a whole month of matching UUID links.
        # Its 304 would mean those games never get a chance to be read again.
        if row["skipped"] and not saved.gone and not self.setting("uuid-links/" + url):
            return Cache()
        return saved

    def clear_cache(self):
        with self.db:
            self.db.execute("DELETE FROM responses")
            self.db.execute("DELETE FROM settings WHERE name LIKE 'uuid-links/%'")
            self.db.execute("DELETE FROM profiles")
            self.db.execute("DELETE FROM lichess_sync")

    def profile(self, name):
        row = self.db.execute("SELECT data FROM profiles WHERE player=?", (name,)).fetchone()
        if not row:
            return {}
        data = json.loads(row[0])
        data["joined"] = format_date(data.get("joined"))
        return data

    def month_pgn(self, name, month, site=CHESS):
        rows = self.db.execute("""
            SELECT g.pgn FROM membership m JOIN games g ON g.id=m.game_id
            WHERE m.platform=? AND m.player=? AND m.month=? ORDER BY g.end_time, g.id""",
                               (site, name.casefold(), month))
        return "\n\n".join(row[0].strip() for row in rows)

    def players(self, site=CHESS):
        return [r[0] for r in self.db.execute("""
            SELECT player FROM membership WHERE platform=? GROUP BY player
            ORDER BY max(game_id) DESC""", (site,))]

    def accounts(self):
        return [account(site, name) for site, name in self.db.execute("""
            SELECT platform,player FROM membership GROUP BY platform,player ORDER BY max(game_id) DESC""")]

    def months(self, name, site=CHESS):
        known = []
        if site == CHESS:
            row = self.db.execute("SELECT months FROM responses WHERE url=?", (endpoint(name),)).fetchone()
            known = json.loads(row[0]) if row and row[0] else []
        local = [r[0] for r in self.db.execute(
            "SELECT DISTINCT month FROM membership WHERE platform=? AND player=?", (site, name.casefold()))]
        return sorted(set(known + local), reverse=True)

    def checked(self, name, month):
        row = self.db.execute("SELECT checked FROM lichess_sync WHERE player=? AND month=?",
                              (name.casefold(), month)).fetchone()
        return row[0] if row else 0

    def store_range(self, name, months, site=CHESS):
        """One transaction for the complete confirmed preview, including its memberships."""
        added = []
        with self.db:
            pairs = months.items() if isinstance(months, dict) else months
            for month, download in pairs:
                if site == CHESS:
                    self._store_download(name, month, download, added)
                else:
                    for entry in download.games:
                        if self.classify(entry) == "conflicts":
                            continue
                        new = self.duplicate(entry) is None
                        game_id = self._save_lichess(entry, name, month)
                        if new:
                            added.append(game_id)
                    self.db.execute("INSERT OR REPLACE INTO lichess_sync VALUES(?,?,?)",
                                    (name.casefold(), month, download.cache.checked))
        return added

    def save_lichess(self, entry, name="", *, remember=False):
        """Opening a preview saves only that game, without marking the month complete."""
        month = datetime.fromtimestamp(entry.end_time, UTC).strftime("%Y/%m")
        with self.db:
            game_id = self._save_lichess(entry, name, month)
            if remember and name:
                self._write_settings(lichess_name=name.casefold(), lichess_month=month)
            return game_id

    def _save_lichess(self, entry, name, month):
        if entry.platform != LICHESS or (name and name.casefold() not in (entry.white_id, entry.black_id)):
            raise ValueError("Не удалось определить участника партии Lichess.")
        game_id = self._upsert(entry, name)
        if name:
            self.db.execute("INSERT OR IGNORE INTO membership VALUES(?, ?, ?, ?)",
                            (LICHESS, name.casefold(), month, game_id))
        return game_id

    def store_download(self, name: str, month: str | None, result: Download):
        with self.db:
            self._store_download(name, month, result)

    def _store_download(self, name, month, result, added=None):
        url = endpoint(name, month)
        validators = json.dumps(asdict(result.cache))
        if result.months is not None or result.games is not None:
            self.db.execute("INSERT OR REPLACE INTO responses VALUES(?,?,?,?)", (
                url, validators, json.dumps(result.months) if result.months is not None else None,
                result.skipped))
        else:
            self.db.execute("""INSERT INTO responses (url,validators) VALUES(?,?)
                            ON CONFLICT(url) DO UPDATE SET validators=excluded.validators""",
                            (url, validators))
        if result.profile is not None:
            self.db.execute("INSERT OR REPLACE INTO profiles VALUES(?, ?)",
                            (name, json.dumps(result.profile, ensure_ascii=False)))
        if result.games is None:
            return
        if result.skipped:
            self._write_settings(**{"uuid-links/" + url: True})
        for entry in result.games:
            entry = entry.identified()
            if self.classify(entry) == "conflicts":
                continue
            new = added is not None and not self.duplicate(entry)
            game_id = self._upsert(entry, name)
            if new:
                added.append(game_id)
            self.db.execute("INSERT OR IGNORE INTO membership VALUES(?, ?, ?, ?)",
                            (CHESS, name.casefold(), month, game_id))

    def skipped(self, name, month):
        row = self.db.execute("SELECT skipped FROM responses WHERE url=?", (endpoint(name, month),)).fetchone()
        return row[0] if row else 0

    def _save_refs(self, game_id, refs):
        self.db.executemany("INSERT OR IGNORE INTO game_refs(ref,game_id) VALUES(?,?)",
                            [(ref, game_id) for ref in refs if ref])

    def duplicate(self, entry, local_only=False):
        for ref in entry.aliases():
            row = self.db.execute("""SELECT r.game_id,g.source,g.platform,g.external_id
                        FROM game_refs r JOIN games g ON g.id=r.game_id WHERE r.ref=?""", (ref,)).fetchone()
            if not row or (local_only and not row["source"].startswith("pgn:")):
                continue
            # A PGN with no reliable link can be identical for two separate server games.
            if ref.startswith("pgn:") and entry.external_id and row["external_id"] and (
                    entry.platform, entry.external_id) != (row["platform"], row["external_id"]):
                continue
            return row["game_id"]
        return None

    def classify(self, entry):
        match = self.duplicate(entry)
        if not match:
            return "fresh"
        previous = self.get_game(match)
        if previous.conflicts_with(entry):
            return "conflicts"
        if entry.source.startswith("pgn:"):
            return "duplicates"
        return "duplicates" if previous == entry else "updates"

    def _upsert(self, entry: Entry, owner: str):
        if entry.source == "demo":
            return self._write_entry(entry, owner, None)
        entry = entry.identified()
        match = self.duplicate(entry)
        if match:
            previous = self.get_game(match)
            if previous.conflicts_with(entry):
                raise ValueError("ID уже занят партией с другими ходами, игроками или результатом.")
            if entry.source.startswith("pgn:"):
                self._save_refs(match, entry.aliases())
                return match
            if previous.pgn.count("[%clk") > entry.pgn.count("[%clk"):
                entry = replace(entry, pgn=previous.pgn)
        game_id = self._write_entry(entry, owner, match)
        self._save_refs(game_id, entry.aliases())
        return game_id

    def _write_entry(self, entry, owner, match):
        values = {**asdict(entry), "owner": owner}
        row = self.db.execute("SELECT id,uuid,owner FROM games WHERE id=? OR source=?",
                              (match, entry.source)).fetchone()
        if row:
            values["uuid"] = values["uuid"] or row["uuid"]
            values["owner"] = row["owner"] or owner
            # Keep the first text for original export, refresh only the analysis copy.
            self.db.execute("""INSERT OR IGNORE INTO originals(game_id,pgn)
                            SELECT id,pgn FROM games WHERE id=? AND pgn!=?""", (row["id"], entry.pgn))
            self.db.execute("""DELETE FROM game_index WHERE game_id=? AND EXISTS(
                            SELECT 1 FROM games WHERE id=? AND (pgn!=? OR control IS NOT ?))""",
                            (row["id"], row["id"], entry.pgn, entry.control))
            assignments = ", ".join(f"{key}=:{key}" for key in values)
            self.db.execute(f"UPDATE games SET {assignments} WHERE id=:id", {**values, "id": row["id"]})
            return row["id"]
        columns = ", ".join(values)
        markers = ", ".join(":" + key for key in values)
        return self.db.execute(f"INSERT INTO games ({columns}) VALUES ({markers})", values).lastrowid

    def aliases(self):
        return dict(self.db.execute("SELECT ref,game_id FROM game_refs"))

    def add_games(self, entries):
        with self.db:
            return [self._upsert(entry, "") for entry in entries]

    def add_game(self, entry: Entry):
        with self.db:
            return self._upsert(entry, "")

    def get_game(self, game_id):
        row = self.db.execute("SELECT * FROM games WHERE id=?", (game_id,)).fetchone()
        return Entry(**{key: row[key] for key in ENTRY_FIELDS}) if row else None

    def original_pgn(self, game_id):
        row = self.db.execute("""SELECT coalesce(o.pgn, g.pgn) FROM games g
                              LEFT JOIN originals o ON o.game_id=g.id WHERE g.id=?""", (game_id,)).fetchone()
        return row[0] if row else ""

    def list_games(self, name="", month="", site=CHESS):
        query = """SELECT g.id, g.white, g.black, g.result, g.end_time, g.control, g.category,
                   g.owner, g.platform, EXISTS(SELECT 1 FROM reports WHERE game_id=g.id AND status='complete') AS reviewed
                   FROM games g """
        params = ()
        if name:
            query += """JOIN membership m ON g.id=m.game_id
                        WHERE m.platform=? AND m.player=? AND m.month=? """
            params = (site, name.casefold(), month)
        else:
            query += "WHERE g.source!='demo' "
        query += "ORDER BY g.end_time DESC, g.id DESC"
        return [summary(row, name) for row in self.db.execute(query, params)]

    def delete_game(self, game_id):
        with self.db:
            for site, name, month in self.db.execute(
                    "SELECT platform,player,month FROM membership WHERE game_id=?", (game_id,)):
                if site == CHESS:
                    self.db.execute("DELETE FROM responses WHERE url=?", (endpoint(name, month),))
                else:
                    self.db.execute("DELETE FROM lichess_sync WHERE player=? AND month=?", (name, month))
            self.db.execute("DELETE FROM games WHERE id=?", (game_id,))
            self.db.execute("DELETE FROM settings WHERE name=?", (f"report/{game_id}",))
            if self.setting("active", {}).get("id") == game_id:
                self.db.execute("DELETE FROM settings WHERE name='active'")

    def begin_report(self, game_id: int, history: str, profile: Profile, total: int) -> int:
        with self.db:
            row = self.db.execute("""
                INSERT INTO reports(game_id,history,profile_key,profile,updated,status,total)
                VALUES(?,?,?,?,?,'partial',?)
                ON CONFLICT(game_id,history,profile_key) DO UPDATE SET updated=excluded.updated
                RETURNING id""", (game_id, history, profile.key, profile.as_json(), time.time_ns(), total))
            return row.fetchone()[0]

    def save_position(self, report: int, ply: int, ev: Evaluation):
        with self.db:
            self.db.execute("DELETE FROM move_checks WHERE report_id=? AND ply IN (?,?)",
                            (report, ply, ply + 1))
            self.db.execute("INSERT OR REPLACE INTO positions VALUES(?,?,?)",
                            (report, ply, json.dumps(asdict(ev))))

    def finish_report(self, report: int) -> bool:
        with self.db:
            saved = self.db.execute("""
                UPDATE reports SET status='complete'
                WHERE id=? AND total=(SELECT count(*) FROM positions
                                      WHERE report_id=? AND ply>=0 AND ply<reports.total)""",
                                    (report, report))
            return bool(saved.rowcount)

    def reports(self, game_id, history):
        return [dict(row) for row in self.db.execute("""
            SELECT r.*, (SELECT count(*) FROM positions p WHERE p.report_id=r.id) AS count
            FROM reports r WHERE game_id=? AND history=? ORDER BY updated DESC""", (game_id, history))]

    def positions(self, report_id, frames=None, damaged=None):
        rows = self.db.execute("SELECT ply,evaluation FROM positions WHERE report_id=?", (report_id,))
        result = {}
        for ply, raw in rows:
            try:
                ev = Evaluation.from_dict(json.loads(raw))
                if valid_score(ev) and (frames is None or 0 <= ply < len(frames) and frames[ply].fen == ev.fen):
                    result[ply] = ev
                    continue
            except (TypeError, ValueError, KeyError, AttributeError):
                pass
            if damaged is not None:
                damaged.add(ply)
        return result

    def completed(self, game_id, history, frames=None):
        # A damaged position should be eligible for a retry, even if its row still exists.
        return {row["profile_key"]: set(self.positions(row["id"], frames))
                for row in self.reports(game_id, history) if row["count"]}
