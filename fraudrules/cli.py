"""Command line: simulate transactions, run the rules, store results and print SQL reports."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .db import connect, load_reports, run_report, save
from .engine import Engine, evaluate
from .generate import Generator
from .rules import default_rules, rules_from_config


def _table(columns, rows) -> str:
    data = [columns] + [[str(v) for v in r] for r in rows]
    widths = [max(len(row[i]) for row in data) for i in range(len(columns))]
    lines = ["  ".join(v.ljust(w) for v, w in zip(row, widths)) for row in data]
    lines.insert(1, "  ".join("-" * w for w in widths))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="fraudrules", description="Rule-based card fraud detection on synthetic data.")
    p.add_argument("--cards", type=int, default=300)
    p.add_argument("--days", type=int, default=30)
    p.add_argument("--fraud-share", type=float, default=0.1, help="share of cards that get an injected fraud pattern")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--config", type=Path, help="JSON file with rule parameters")
    p.add_argument("--review-at", type=int, default=40)
    p.add_argument("--decline-at", type=int, default=80)
    p.add_argument("--db", default=":memory:", help="SQLite file to write (default: in memory)")
    args = p.parse_args(argv)

    rules = rules_from_config(json.loads(args.config.read_text())) if args.config else default_rules()
    engine = Engine(rules, review_at=args.review_at, decline_at=args.decline_at)
    try:
        txns = Generator(seed=args.seed).generate(args.cards, args.days, args.fraud_share)
    except ValueError as e:
        p.error(str(e))
    decisions = engine.run(txns)

    if args.db != ":memory:":
        Path(args.db).unlink(missing_ok=True)
    con = connect(args.db)
    save(con, decisions, engine)

    m = evaluate(decisions, engine)
    print(f"{len(txns)} synthetic transactions, {sum(1 for t in txns if t.label)} labelled as fraud\n")
    print(f"Flagged (review or decline): precision {m['precision']}, recall {m['recall']} "
          f"(TP {m['tp']}, FP {m['fp']}, FN {m['fn']})\n")
    for name in load_reports():
        cols, rows = run_report(con, name)
        print(f"## {name}\n{_table(cols, rows)}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
