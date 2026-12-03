"""SQLite storage and SQL reports."""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path

from .engine import Engine
from .model import Decision

SQL_DIR = Path(__file__).resolve().parent.parent / "sql"


def connect(path: str | Path = ":memory:") -> sqlite3.Connection:
    con = sqlite3.connect(path)
    con.execute("PRAGMA foreign_keys = ON")
    con.executescript((SQL_DIR / "schema.sql").read_text(encoding="utf-8"))
    return con


def save(con: sqlite3.Connection, decisions: list[Decision], engine: Engine) -> None:
    with con:
        con.executemany(
            "INSERT INTO transactions VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            [
                (d.txn.txn_id, d.txn.card_id, d.txn.timestamp.isoformat(), d.txn.amount, d.txn.merchant, d.txn.mcc,
                 d.txn.country, d.txn.channel, int(d.txn.three_ds), d.txn.label, d.score, engine.outcome(d))
                for d in decisions
            ],
        )
        con.executemany(
            "INSERT INTO alerts VALUES (?,?,?,?)",
            [(a.txn_id, a.rule, a.score, a.reason) for d in decisions for a in d.alerts],
        )


def load_reports(path: Path = SQL_DIR / "reports.sql") -> dict[str, str]:
    """Splits reports.sql into named queries using `-- name: <name>` markers."""
    text = path.read_text(encoding="utf-8")
    parts = re.split(r"^-- name: (\w+)\s*$", text, flags=re.MULTILINE)
    return {parts[i]: parts[i + 1].strip() for i in range(1, len(parts), 2)}


def run_report(con: sqlite3.Connection, name: str) -> tuple[list[str], list[tuple]]:
    cur = con.execute(load_reports()[name])
    return [c[0] for c in cur.description], cur.fetchall()
