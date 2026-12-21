"""QA id aliases: removing duplicate questions must not orphan browser ratings.

Ratings live in users' browsers keyed by QA id. Every id that
``remove_duplicates.py`` deletes is recorded in ``qa_id_aliases`` and exported
as ``index.json#id_aliases`` so the frontend can move its ratings to the QA
that was kept.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.append(str(REPO_ROOT))
sys.path.append(str(REPO_ROOT / "scripts"))

from export_static_data import export  # noqa: E402
from remove_duplicates import remove_duplicates  # noqa: E402
from utils.db import ensure_schema  # noqa: E402
from utils.qa_aliases import load_aliases, record_aliases, resolve_aliases  # noqa: E402

FILE = "AliasFetcher_k_001.txt"


@pytest.fixture
def assembly(tmp_path, monkeypatch):
    (tmp_path / "alias_assembly.yaml").write_text(
        "db_path: db.sqlite\npii_files: []\n", encoding="utf-8"
    )
    monkeypatch.setenv("CONFIG_DIR", str(tmp_path))
    db_path = tmp_path / "db.sqlite"
    conn = sqlite3.connect(db_path)
    ensure_schema(conn)
    conn.execute(
        "INSERT INTO meetings (file_name, date, name, participants) "
        "VALUES (?, '2026年02月26日01号', 'テスト委員会', '[]')",
        (FILE,),
    )
    conn.commit()
    yield tmp_path, db_path, conn
    conn.close()


def _add_question(conn: sqlite3.Connection, uuid: str, comment: str) -> int:
    speech = json.dumps([{"mark": "◆", "role": "委員", "comment": comment}], ensure_ascii=False)
    cur = conn.execute(
        "INSERT INTO questions (uuid, file_name, topic_intro, QA, questioner, questioner_party) "
        "VALUES (?, ?, '[]', ?, '議員A', '')",
        (uuid, FILE, speech),
    )
    conn.commit()
    return cur.lastrowid


def _question_ids(conn: sqlite3.Connection) -> list[int]:
    return [r[0] for r in conn.execute("SELECT id FROM questions ORDER BY id")]


def _read_index(root: Path) -> dict:
    return json.loads((root / "out" / "data" / "index.json").read_text(encoding="utf-8"))


def test_remove_duplicates_aliases_every_deleted_question(assembly):
    _, db_path, conn = assembly
    a1 = _add_question(conn, "a-1", "質問A")
    b = _add_question(conn, "b", "質問B")
    a2 = _add_question(conn, "a-2", "質問A")
    a3 = _add_question(conn, "a-3", "質問A")

    remove_duplicates(db_path)

    assert _question_ids(conn) == [a1, b]
    assert load_aliases(conn) == {a2: a1, a3: a1}

    # A second run finds nothing more to delete and keeps the aliases.
    remove_duplicates(db_path)
    assert _question_ids(conn) == [a1, b]
    assert load_aliases(conn) == {a2: a1, a3: a1}


def test_later_duplicates_are_added_to_the_table(assembly):
    _, db_path, conn = assembly
    a1 = _add_question(conn, "a-1", "質問A")
    a2 = _add_question(conn, "a-2", "質問A")
    remove_duplicates(db_path)

    a3 = _add_question(conn, "a-3", "質問A")
    remove_duplicates(db_path)

    assert _question_ids(conn) == [a1]
    assert load_aliases(conn) == {a2: a1, a3: a1}


def test_record_aliases_keeps_chains_one_hop_long(assembly):
    _, _, conn = assembly
    record_aliases(conn, {1: 2})
    record_aliases(conn, {2: 3})
    assert load_aliases(conn) == {1: 3, 2: 3}


def test_resolve_aliases_ends_at_live_ids():
    aliases = {1: 2, 2: 3, 4: 5, 6: 7, 7: 6, 8: 9}
    live = {3, 8, 9}
    # 1 -> 2 -> 3 follows the chain; 4 -> 5 reaches no live id; 6 <-> 7 is a
    # cycle; 8 is live itself, so its own ratings must stay with it.
    assert resolve_aliases(aliases, live) == {1: 3, 2: 3}


def test_backfill_from_snapshot(assembly, tmp_path):
    _, db_path, conn = assembly
    a1 = _add_question(conn, "a-1", "質問A")
    b1 = _add_question(conn, "b-1", "質問B")
    a2 = _add_question(conn, "a-2", "質問A")
    b2 = _add_question(conn, "b-2", "質問B")
    gone = _add_question(conn, "c", "質問C")
    snapshot = tmp_path / "before.sqlite"
    shutil.copy(db_path, snapshot)

    # What an earlier remove_duplicates.py did: delete without recording.
    # ``gone`` was removed for another reason and has no counterpart.
    conn.executemany("DELETE FROM questions WHERE id = ?", [(a2,), (b2,), (gone,)])
    conn.commit()

    remove_duplicates(db_path, backfill_from=snapshot)

    assert _question_ids(conn) == [a1, b1]
    assert load_aliases(conn) == {a2: a1, b2: b1}


def test_export_publishes_aliases(assembly):
    root, db_path, conn = assembly
    a1 = _add_question(conn, "a-1", "質問A")
    b = _add_question(conn, "b", "質問B")
    a2 = _add_question(conn, "a-2", "質問A")
    remove_duplicates(db_path)
    # Inserted after the cleanup: the exporter skips it and aliases it too.
    a3 = _add_question(conn, "a-3", "質問A")
    # An alias whose QA was later deleted outright points at nothing.
    record_aliases(conn, {9999: 9998})
    conn.commit()

    stats = export("alias_assembly", root / "out")

    assert stats == {"qas": 2, "meetings": 1, "skipped_duplicates": 1, "id_aliases": 2}
    index = _read_index(root)
    assert [q["id"] for q in index["qas"]] == [a1, b]
    assert index["id_aliases"] == {str(a2): a1, str(a3): a1}


def test_export_without_alias_table(assembly):
    root, _, conn = assembly
    conn.execute("DROP TABLE qa_id_aliases")
    conn.commit()
    _add_question(conn, "a-1", "質問A")

    export("alias_assembly", root / "out")

    assert _read_index(root)["id_aliases"] == {}
