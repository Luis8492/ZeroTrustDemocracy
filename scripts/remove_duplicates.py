import argparse
import sqlite3
import sys
from pathlib import Path
from typing import Dict, List, Optional

sys.path.append(str(Path(__file__).resolve().parent.parent))
from config_loader import load
from utils.db import ensure_schema
from utils.logger import get_logger
from utils.qa_aliases import aliases_from_snapshot, duplicate_question_ids, record_aliases

logger = get_logger(__name__)


def remove_duplicate_questions(conn: sqlite3.Connection) -> int:
    """Delete duplicate questions rows, keeping the lowest id of each group.

    Browser-side ratings are keyed by QA id, so every deleted id is first
    recorded in ``qa_id_aliases`` pointing at the kept id; the exporter
    publishes the table and the frontend moves those ratings over.
    Does not commit.
    """
    aliases = duplicate_question_ids(conn)
    record_aliases(conn, aliases)
    conn.executemany("DELETE FROM questions WHERE id = ?", [(old_id,) for old_id in aliases])
    return len(aliases)


def remove_duplicates(db_path: Path, backfill_from: Optional[Path] = None) -> None:
    if not db_path.exists():
        logger.error(f"Database not found: {db_path}")
        return

    conn = sqlite3.connect(db_path)
    ensure_schema(conn)
    cur = conn.cursor()

    if backfill_from is not None:
        aliases, unmatched = aliases_from_snapshot(conn, backfill_from)
        record_aliases(conn, aliases)
        logger.info(
            f"Recorded {len(aliases)} QA id aliases from {backfill_from}"
            f" ({unmatched} missing ids match no current QA)"
        )

    tables: Dict[str, List[str]] = {
        "minutes": ["url", "file_name", "analyzed"],
        "meetings": ["file_name", "date", "name"],
        "downloaded_minutes_url_helper": ["url"],
    }

    for table, columns in tables.items():
        group_cols = ", ".join(columns)
        logger.info(f"Removing duplicates from {table}")
        cur.execute(
            f"""
DELETE FROM {table}
WHERE rowid NOT IN (
    SELECT MIN(rowid)
    FROM {table}
    GROUP BY {group_cols}
)
"""
        )
        logger.info(f"Deleted {cur.rowcount} rows from {table}")

    logger.info("Removing duplicates from questions")
    deleted = remove_duplicate_questions(conn)
    logger.info(f"Deleted {deleted} rows from questions (ids kept in qa_id_aliases)")

    conn.commit()
    conn.close()
    logger.info("Duplicate removal complete")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Remove duplicate rows from an assembly's SQLite DB")
    parser.add_argument("--municipality", default="sample")
    parser.add_argument(
        "--backfill-from",
        type=Path,
        metavar="SNAPSHOT_DB",
        help="copy of the DB taken before an earlier run that recorded no aliases; "
        "each questions id it has and the DB lacks is aliased to the current QA "
        "with the same content",
    )
    args = parser.parse_args()
    db_path = Path(load(args.municipality)["db_path"])
    remove_duplicates(db_path, args.backfill_from)
