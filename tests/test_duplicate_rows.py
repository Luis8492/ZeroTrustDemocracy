"""Regression tests for duplicated rows.

A minute re-downloaded under a new URL gets a new ``minutes`` row and is
analyzed again. That used to add another ``meetings`` row and a fresh copy of
every QA each time, and the exporter's joins then emitted each QA once per
``meetings`` row x ``minutes`` row, until one meeting's JSON outgrew the
static host's per-file size limit.
"""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.append(str(REPO_ROOT))
sys.path.append(str(REPO_ROOT / "scripts"))

from app import minute_analyzer  # noqa: E402
from export_static_data import export  # noqa: E402
from utils.db import ensure_schema  # noqa: E402

FILE = "DupFetcher_k_001.txt"

MINUTE = {
    "file_name": FILE,
    "meeting": {"date": "2026年02月26日01号", "name": "テスト委員会", "participants": ["議員A"]},
    "QAs": [
        [
            [{"mark": "○", "role": "委員長", "name": "委員長", "comment": "議題に入ります。"}],
            [
                {"mark": "◆", "role": "委員", "name": "議員A", "comment": "質問1"},
                {"mark": "◎", "role": "課長", "name": "課長", "comment": "答弁1"},
            ],
            [
                {"mark": "◆", "role": "委員", "name": "議員B", "comment": "質問2"},
                {"mark": "◎", "role": "課長", "name": "課長", "comment": "答弁2"},
            ],
        ]
    ],
}


def _add_minutes_row(conn: sqlite3.Connection, url: str, minute_uuid: str) -> None:
    conn.execute(
        "INSERT INTO minutes (uuid, url, file_name, fetcher, analyzed) VALUES (?, ?, ?, 'DupFetcher', 1)",
        (minute_uuid, url, FILE),
    )
    conn.commit()


def _question_ids(conn: sqlite3.Connection) -> list[int]:
    return [r[0] for r in conn.execute("SELECT id FROM questions ORDER BY id")]


def test_reanalysis_after_redownload_adds_no_rows(tmp_path):
    conn = sqlite3.connect(tmp_path / "db.sqlite")
    ensure_schema(conn)

    _add_minutes_row(conn, "https://example.test/?FINO=1&UNID=k_001", "minute-1")
    minute_analyzer.save_minute_to_db(MINUTE, conn)
    first_ids = _question_ids(conn)
    assert len(first_ids) == 2

    # Re-download: new URL, so a new minutes row with a new uuid, then the
    # analyzer runs on the same file again.
    _add_minutes_row(conn, "https://example.test/?FINO=2&UNID=k_001", "minute-2")
    minute_analyzer.save_minute_to_db(MINUTE, conn)

    assert conn.execute("SELECT COUNT(*) FROM meetings").fetchone()[0] == 1
    assert _question_ids(conn) == first_ids


@pytest.fixture
def assembly(tmp_path, monkeypatch):
    (tmp_path / "dup_assembly.yaml").write_text(
        "db_path: db.sqlite\npii_files: []\n", encoding="utf-8"
    )
    monkeypatch.setenv("CONFIG_DIR", str(tmp_path))
    conn = sqlite3.connect(tmp_path / "db.sqlite")
    ensure_schema(conn)
    yield tmp_path, conn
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


def test_export_emits_each_question_once(assembly):
    root, conn = assembly
    for _ in range(3):
        conn.execute(
            "INSERT INTO meetings (file_name, date, name, participants) VALUES (?, '2026年02月26日01号', 'テスト委員会', '[]')",
            (FILE,),
        )
    for n in range(3):
        _add_minutes_row(conn, f"https://example.test/?FINO={n}&UNID=k_001", f"minute-{n}")
    conn.execute(
        "INSERT INTO downloaded_minutes_url_helper (url, metadata) VALUES (?, ?)",
        ("https://example.test/?FINO=1&UNID=k_001", json.dumps({"questioner_party": "テスト会派"})),
    )
    first = _add_question(conn, "qa-1", "質問1")
    second = _add_question(conn, "qa-2", "質問2")
    copy = _add_question(conn, "qa-1-copy", "質問1")  # same content stored again under a new uuid
    conn.commit()

    stats = export("dup_assembly", root / "out")

    assert stats == {"qas": 2, "meetings": 1, "skipped_duplicates": 1, "id_aliases": 1}
    index = json.loads((root / "out" / "data" / "index.json").read_text(encoding="utf-8"))
    assert [q["id"] for q in index["qas"]] == [first, second]
    assert index["id_aliases"] == {str(copy): first}
    assert {q["questioner_party"] for q in index["qas"]} == {"テスト会派"}
    meeting = json.loads(
        (root / "out" / "data" / "meetings" / "DupFetcher_k_001.json").read_text(encoding="utf-8")
    )
    assert [q["id"] for q in meeting["qas"]] == [first, second]
