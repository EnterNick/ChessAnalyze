"""Upgrade pre-1.6 databases inside Library's transaction, after a verified backup."""

from .accounts import CHESS, LOCAL, account
from .game import Entry

COLUMNS = {
    "platform": "TEXT NOT NULL DEFAULT 'local'",
    "external_id": "TEXT NOT NULL DEFAULT ''",
    "white_id": "TEXT NOT NULL DEFAULT ''",
    "black_id": "TEXT NOT NULL DEFAULT ''",
    "created_at": "INTEGER NOT NULL DEFAULT 0",
    "last_move_at": "INTEGER NOT NULL DEFAULT 0",
    "line_key": "TEXT NOT NULL DEFAULT ''",
}

MEMBERSHIP = """
CREATE TABLE IF NOT EXISTS membership (
    platform TEXT NOT NULL, player TEXT NOT NULL, month TEXT NOT NULL,
    game_id INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
    PRIMARY KEY (platform, player, month, game_id)
)"""


def upgrade(db, entry_fields):
    columns = {row["name"] for row in db.execute("PRAGMA table_info(games)")}
    for name, spec in COLUMNS.items():
        if name not in columns:
            db.execute(f"ALTER TABLE games ADD COLUMN {name} {spec}")
    if "platform" not in {r["name"] for r in db.execute("PRAGMA table_info(membership)")}:
        db.execute("ALTER TABLE membership RENAME TO old_membership")
        db.execute(MEMBERSHIP)
        db.execute("""INSERT INTO membership SELECT ?,lower(player),month,game_id
                      FROM old_membership""", (CHESS,))
        db.execute("DROP TABLE old_membership")
    db.execute("CREATE INDEX IF NOT EXISTS by_site ON games(platform,external_id)")
    db.execute("CREATE INDEX IF NOT EXISTS by_game ON membership(game_id)")
    for row in db.execute("SELECT * FROM games WHERE source!='demo' ORDER BY id"):
        old = Entry(**{field: row[field] for field in entry_fields})
        try:
            entry = old.identified()
        except ValueError:
            # Preserve previously accepted files with contradictory header tags as local PGN.
            entry = old.identified({})
        db.execute("""UPDATE games SET platform=?,external_id=?,white_id=?,black_id=?
                      WHERE id=?""", (entry.platform, entry.external_id, entry.white_id, entry.black_id, row["id"]))
        db.executemany("INSERT OR IGNORE INTO game_refs(ref,game_id) VALUES(?,?)",
                       [(ref, row["id"]) for ref in entry.aliases() if ref])
    # Manual sides in 1.5 applied to local files. Keep the unassigned ("all") view intact.
    for game_id, player, side in db.execute("SELECT * FROM player_sides WHERE player!=''").fetchall():
        if not player.startswith(LOCAL + ":"):
            db.execute("INSERT OR IGNORE INTO player_sides VALUES(?,?,?)",
                       (game_id, account(LOCAL, player), side))
    if db.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("Нарушены связи в библиотеке. Перенос отменён.")
