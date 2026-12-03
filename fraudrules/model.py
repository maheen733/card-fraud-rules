"""Data types shared by the generator, rules and engine."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True)
class Transaction:
    txn_id: str
    card_id: str
    timestamp: datetime
    amount: float            # in EUR
    merchant: str
    mcc: str                 # merchant category code, e.g. "5411" groceries
    country: str             # ISO 3166-1 alpha-2 country of the merchant
    channel: str             # "POS" (card present) or "ECOM" (card not present)
    three_ds: bool = False   # 3-D Secure authentication completed (ECOM only)
    label: str = ""          # synthetic ground truth: "" (normal) or the injected fraud pattern


@dataclass(frozen=True)
class Alert:
    txn_id: str
    rule: str
    score: int
    reason: str


@dataclass
class Decision:
    txn: Transaction
    alerts: list[Alert] = field(default_factory=list)

    @property
    def score(self) -> int:
        return sum(a.score for a in self.alerts)

    def outcome(self, review_at: int, decline_at: int) -> str:
        if self.score >= decline_at:
            return "DECLINE"
        if self.score >= review_at:
            return "REVIEW"
        return "APPROVE"
