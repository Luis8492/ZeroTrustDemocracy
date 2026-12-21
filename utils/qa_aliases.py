"""Retired QA ids and the QA each one now stands for.

Browsers store ratings keyed by QA id (``frontend/src/lib/db.ts``). When a
``questions`` row is deleted because it repeats another row, ratings made on
the deleted id would otherwise point at nothing: they drop out of the
statistics and the same content is offered again as unrated. So every id that
``scripts/remove_duplicates.py`` deletes is recorded in ``qa_id_aliases`` with
the id of the row that was kept. The exporter publishes the table as
``index.json#id_aliases`` and the frontend moves ratings to the kept id.

Aliases never change an existing QA id: they only name ids that no longer
exist in ``questions``.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Dict, Iterable, Mapping, Set, Tuple

# Two questions rows with equal values in these columns are duplicates.
QUESTION_KEY_COLUMNS: Tuple[str, ...] = ("file_name", "topic_intro", "QA", "questioner")

ALIAS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS qa_id_aliases (
    old_id INTEGER PRIMARY KEY,
    new_id INTEGER NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
)
"""

_KEY_SQL = ", ".join(QUESTION_KEY_COLUMNS)


def duplicate_question_ids(conn: sqlite3.Connection) -> Dict[int, int]:
    """Map the id of every duplicate questions row to the lowest id of its group.

    The lowest id is the oldest row, the one browsers are most likely to hold
    ratings for. NULLs compare equal here, as in ``GROUP BY``.
    """
    rows = conn.execute(
        f"""
        SELECT id, keep_id FROM (
            SELECT id, MIN(id) OVER (PARTITION BY {_KEY_SQL}) AS keep_id
              FROM questions
        )
        WHERE id != keep_id
        """
    )
    return {old_id: keep_id for old_id, keep_id in rows}


def record_aliases(conn: sqlite3.Connection, aliases: Mapping[int, int]) -> None:
    """Store ``old_id -> new_id`` aliases, keeping every chain one hop long.

    An alias that pointed at an id retired now is moved to that id's new
    target, so ``A -> B`` followed by ``B -> C`` leaves ``A -> C, B -> C``.
    Does not commit.
    """
    conn.execute(ALIAS_TABLE_SQL)
    for old_id, new_id in aliases.items():
        if old_id == new_id:
            continue
        conn.execute("UPDATE qa_id_aliases SET new_id = ? WHERE new_id = ?", (new_id, old_id))
        conn.execute(
            "INSERT INTO qa_id_aliases (old_id, new_id) VALUES (?, ?) "
            "ON CONFLICT(old_id) DO UPDATE SET new_id = excluded.new_id",
            (old_id, new_id),
        )


def load_aliases(conn: sqlite3.Connection) -> Dict[int, int]:
    """Return the stored aliases; empty for a DB that predates the table."""
    has_table = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'qa_id_aliases'"
    ).fetchone()
    if not has_table:
        return {}
    return {old_id: new_id for old_id, new_id in conn.execute("SELECT old_id, new_id FROM qa_id_aliases")}


def resolve_aliases(aliases: Mapping[int, int], live_ids: Iterable[int]) -> Dict[int, int]:
    """Follow each alias to a live id and drop the ones that reach none.

    An id that is itself live is never aliased: its own ratings stay its own.
    """
    live: Set[int] = set(live_ids)
    resolved: Dict[int, int] = {}
    for old_id in aliases:
        if old_id in live:
            continue
        target = aliases[old_id]
        seen = {old_id}
        while target not in live and target in aliases and target not in seen:
            seen.add(target)
            target = aliases[target]
        if target in live:
            resolved[old_id] = target
    return resolved


def aliases_from_snapshot(
    conn: sqlite3.Connection, snapshot_path: Path
) -> Tuple[Dict[int, int], int]:
    """Aliases for questions ids a DB snapshot had and ``conn`` no longer has.

    Use it when rows were deleted before aliases were recorded: each missing
    id maps to the lowest live id with the same content. Returns the aliases
    and the number of missing ids that match no live row (removed for some
    other reason, e.g. ``remove_non_question_qas.py``).
    """
    keep_by_key: Dict[tuple, int] = {}
    live_ids: Set[int] = set()
    for row in conn.execute(f"SELECT id, {_KEY_SQL} FROM questions ORDER BY id"):
        live_ids.add(row[0])
        keep_by_key.setdefault(tuple(row[1:]), row[0])

    snapshot = sqlite3.connect(f"file:{snapshot_path}?mode=ro", uri=True)
    try:
        snapshot_rows = snapshot.execute(f"SELECT id, {_KEY_SQL} FROM questions ORDER BY id").fetchall()
    finally:
        snapshot.close()

    aliases: Dict[int, int] = {}
    unmatched = 0
    for row in snapshot_rows:
        old_id = row[0]
        if old_id in live_ids:
            continue
        new_id = keep_by_key.get(tuple(row[1:]))
        if new_id is None:
            unmatched += 1
        else:
            aliases[old_id] = new_id
    return aliases, unmatched
