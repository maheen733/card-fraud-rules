"""Runs rules over a stream of transactions in time order."""

from __future__ import annotations

from collections import defaultdict
from typing import Iterable

from .model import Decision, Transaction
from .rules import Rule, default_rules


class Engine:
    def __init__(self, rules: list[Rule] | None = None, review_at: int = 40, decline_at: int = 80,
                 history_limit: int = 200):
        if review_at > decline_at:
            raise ValueError("review_at must not be higher than decline_at")
        self.rules = rules if rules is not None else default_rules()
        self.review_at = review_at
        self.decline_at = decline_at
        self.history_limit = history_limit
        self._history: dict[str, list[Transaction]] = defaultdict(list)

    def process(self, txn: Transaction) -> Decision:
        history = self._history[txn.card_id]
        if history and txn.timestamp < history[-1].timestamp:
            raise ValueError(f"transaction {txn.txn_id} is older than the previous one on card {txn.card_id}")
        decision = Decision(txn)
        for rule in self.rules:
            alert = rule.check(txn, history)
            if alert:
                decision.alerts.append(alert)
        history.append(txn)
        if len(history) > self.history_limit:
            del history[0]
        return decision

    def run(self, transactions: Iterable[Transaction]) -> list[Decision]:
        return [self.process(t) for t in sorted(transactions, key=lambda t: (t.timestamp, t.txn_id))]

    def outcome(self, decision: Decision) -> str:
        return decision.outcome(self.review_at, self.decline_at)


def evaluate(decisions: list[Decision], engine: Engine) -> dict:
    """Compares flagged transactions (REVIEW or DECLINE) with the synthetic labels."""
    tp = fp = fn = tn = 0
    for d in decisions:
        flagged = engine.outcome(d) != "APPROVE"
        fraud = bool(d.txn.label)
        if flagged and fraud:
            tp += 1
        elif flagged:
            fp += 1
        elif fraud:
            fn += 1
        else:
            tn += 1
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "precision": round(precision, 3), "recall": round(recall, 3)}
