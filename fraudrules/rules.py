"""Fraud detection rules.

Each rule looks at one incoming transaction together with the card's earlier
transactions (oldest first) and returns an Alert or None. Rules are small and
independent so that each one can be tested, tuned and explained on its own,
which is how rule-based fraud systems are usually operated: analysts need to
know *which* rule fired and why.

All thresholds are parameters with defaults, so they can be tuned from a
JSON config without changing code.
"""

from __future__ import annotations

from dataclasses import dataclass, fields
from datetime import timedelta
from statistics import mean

from .model import Alert, Transaction

# Merchant categories often targeted because goods are easy to resell or
# hard to trace (electronics, jewellery, money transfer, gambling, gift cards).
HIGH_RISK_MCC = {"5732", "5944", "4829", "7995", "5815"}


class Rule:
    name = "rule"

    def check(self, txn: Transaction, history: list[Transaction]) -> Alert | None:  # pragma: no cover
        raise NotImplementedError


@dataclass
class HighAmountRule(Rule):
    """Amount far above the card's own average (needs some history to be fair)."""

    multiplier: float = 5.0
    min_history: int = 5
    min_amount: float = 200.0
    score: int = 40
    name: str = "high_amount"

    def check(self, txn, history):
        if len(history) < self.min_history or txn.amount < self.min_amount:
            return None
        avg = mean(t.amount for t in history)
        if txn.amount >= self.multiplier * avg:
            return Alert(txn.txn_id, self.name, self.score,
                         f"{txn.amount:.2f} EUR is {txn.amount / avg:.1f}x the card's average of {avg:.2f} EUR")
        return None


@dataclass
class VelocityRule(Rule):
    """Too many transactions on one card within a short window."""

    max_count: int = 5
    window_minutes: int = 10
    score: int = 35
    name: str = "velocity"

    def check(self, txn, history):
        since = txn.timestamp - timedelta(minutes=self.window_minutes)
        recent = [t for t in history if t.timestamp > since]
        count = len(recent) + 1  # include the current one
        if count > self.max_count:
            return Alert(txn.txn_id, self.name, self.score,
                         f"{count} transactions within {self.window_minutes} minutes (limit {self.max_count})")
        return None


@dataclass
class CardTestingRule(Rule):
    """Several tiny online payments in a row: fraudsters test stolen card numbers this way."""

    small_amount: float = 2.0
    min_count: int = 3
    window_minutes: int = 30
    score: int = 45
    name: str = "card_testing"

    def check(self, txn, history):
        if txn.channel != "ECOM" or txn.amount > self.small_amount:
            return None
        since = txn.timestamp - timedelta(minutes=self.window_minutes)
        small = [t for t in history if t.timestamp > since and t.channel == "ECOM" and t.amount <= self.small_amount]
        count = len(small) + 1
        if count >= self.min_count:
            return Alert(txn.txn_id, self.name, self.score,
                         f"{count} online payments of at most {self.small_amount:.2f} EUR within {self.window_minutes} minutes")
        return None


@dataclass
class ImpossibleTravelRule(Rule):
    """Card-present payments in two different countries too close together in time."""

    min_hours: float = 2.0
    score: int = 50
    name: str = "impossible_travel"

    def check(self, txn, history):
        if txn.channel != "POS":
            return None
        last_pos = next((t for t in reversed(history) if t.channel == "POS"), None)
        if last_pos is None or last_pos.country == txn.country:
            return None
        hours = (txn.timestamp - last_pos.timestamp).total_seconds() / 3600
        if hours < self.min_hours:
            return Alert(txn.txn_id, self.name, self.score,
                         f"card present in {last_pos.country} and {txn.country} only {hours:.1f} h apart")
        return None


@dataclass
class UnauthenticatedHighRiskRule(Rule):
    """Online payment at a high-risk merchant without 3-D Secure authentication."""

    min_amount: float = 100.0
    score: int = 30
    name: str = "no_3ds_high_risk_mcc"

    def check(self, txn, history):
        if txn.channel == "ECOM" and not txn.three_ds and txn.mcc in HIGH_RISK_MCC and txn.amount >= self.min_amount:
            return Alert(txn.txn_id, self.name, self.score,
                         f"{txn.amount:.2f} EUR at high-risk merchant category {txn.mcc} without 3-D Secure")
        return None


RULE_CLASSES = {
    cls.name: cls
    for cls in (HighAmountRule, VelocityRule, CardTestingRule, ImpossibleTravelRule, UnauthenticatedHighRiskRule)
}


def default_rules() -> list[Rule]:
    return [cls() for cls in RULE_CLASSES.values()]


def rules_from_config(config: dict) -> list[Rule]:
    """Builds rules from a dict like {"velocity": {"max_count": 4}, "high_amount": {"enabled": false}}."""
    unknown = set(config) - set(RULE_CLASSES)
    if unknown:
        raise ValueError(f"unknown rule(s) in config: {', '.join(sorted(unknown))}")
    rules = []
    for name, cls in RULE_CLASSES.items():
        params = dict(config.get(name, {}))
        if not params.pop("enabled", True):
            continue
        allowed = {f.name for f in fields(cls)} - {"name"}
        bad = set(params) - allowed
        if bad:
            raise ValueError(f"unknown parameter(s) for rule '{name}': {', '.join(sorted(bad))} "
                             f"(allowed: {', '.join(sorted(allowed))})")
        rules.append(cls(**params))
    return rules
