"""Synthetic card transactions with injected fraud patterns.

Everything here is invented. Normal behaviour: each card has a home country
and a typical spend level, and makes a few purchases per day at everyday
merchants. Fraud patterns are then injected on a small share of cards and
labelled, so rule performance can be measured.
"""

from __future__ import annotations

import random
from datetime import datetime, timedelta

from .model import Transaction

EVERYDAY = [  # (merchant, mcc, channel)
    ("REWE", "5411", "POS"), ("Lidl", "5411", "POS"), ("dm-drogerie", "5912", "POS"),
    ("Deutsche Bahn", "4112", "ECOM"), ("Bakery", "5462", "POS"), ("Cinema", "7832", "POS"),
    ("Online bookshop", "5942", "ECOM"), ("Fuel station", "5541", "POS"), ("Restaurant", "5812", "POS"),
    ("Streaming service", "4899", "ECOM"),
]
HIGH_RISK = [("Electronics webshop", "5732"), ("Jewellery online", "5944"), ("Gift card store", "5815")]
COUNTRIES = ["DE", "DE", "DE", "DE", "NL", "AT", "FR"]
FOREIGN = ["US", "BR", "NG", "TH", "RU", "GB", "ES"]

PATTERNS = ["card_testing", "impossible_travel", "high_amount", "no_3ds_high_risk"]


# Fraud is injected after a week of normal history, so at least one more day is needed.
MIN_DAYS_WITH_FRAUD = 8


class Generator:
    def __init__(self, seed: int = 42, start: datetime | None = None):
        self.rng = random.Random(seed)
        self.start = start or datetime(2026, 1, 1)
        self._n = 0

    def _id(self) -> str:
        self._n += 1
        return f"T{self._n:07d}"

    def _normal_day(self, card, day_start, home, avg):
        txns = []
        for _ in range(self.rng.randint(0, 4)):
            merchant, mcc, channel = self.rng.choice(EVERYDAY)
            ts = day_start + timedelta(minutes=self.rng.randint(7 * 60, 22 * 60))
            amount = round(max(1.0, self.rng.gauss(avg, avg / 3)), 2)
            txns.append(Transaction(self._id(), card, ts, amount, merchant, mcc, home, channel,
                                    three_ds=channel == "ECOM" and self.rng.random() < 0.9))
        # Legitimate but unusual behaviour, so the rules also produce false positives
        # as they would on real data.
        r = self.rng.random()
        ts = day_start + timedelta(minutes=self.rng.randint(9 * 60, 20 * 60))
        if r < 0.01:     # a planned big purchase (new laptop, furniture)
            txns.append(Transaction(self._id(), card, ts, round(avg * self.rng.uniform(6, 12), 2),
                                    "Furniture store", "5712", home, "POS"))
        elif r < 0.015:  # online electronics at a shop that does not use 3-D Secure
            txns.append(Transaction(self._id(), card, ts, round(self.rng.uniform(100, 400), 2),
                                    "Electronics webshop", "5732", home, "ECOM", three_ds=False))
        elif r < 0.018:  # a real trip: home in the morning, abroad a few hours later
            txns.append(Transaction(self._id(), card, day_start + timedelta(hours=7), round(avg, 2),
                                    "Airport cafe", "5814", home, "POS"))
            txns.append(Transaction(self._id(), card, day_start + timedelta(hours=7 + self.rng.uniform(1.5, 6)),
                                    round(avg * 2, 2), "Hotel", "7011", self.rng.choice(FOREIGN), "POS"))
        return txns

    def _inject(self, pattern, card, when, home, avg):
        if pattern == "card_testing":
            out = []
            for i in range(self.rng.randint(3, 6)):
                out.append(Transaction(self._id(), card, when + timedelta(minutes=2 * i),
                                       round(self.rng.uniform(0.5, 1.99), 2), "Unknown webshop", "5999",
                                       self.rng.choice(FOREIGN), "ECOM", False, pattern))
            # followed by a large purchase once the card "works"
            out.append(Transaction(self._id(), card, when + timedelta(minutes=15), round(self.rng.uniform(300, 900), 2),
                                   "Electronics webshop", "5732", self.rng.choice(FOREIGN), "ECOM", False, pattern))
            return out
        if pattern == "impossible_travel":
            return [
                Transaction(self._id(), card, when, round(avg, 2), "Supermarket", "5411", home, "POS"),
                Transaction(self._id(), card, when + timedelta(minutes=self.rng.randint(20, 90)),
                            round(self.rng.uniform(150, 600), 2), "Duty-free shop", "5309",
                            self.rng.choice(FOREIGN), "POS", label=pattern),
            ]
        if pattern == "high_amount":
            return [Transaction(self._id(), card, when, round(avg * self.rng.uniform(8, 20), 2), "Luxury goods",
                                "5944", home, "POS", label=pattern)]
        if pattern == "no_3ds_high_risk":
            merchant, mcc = self.rng.choice(HIGH_RISK)
            return [Transaction(self._id(), card, when, round(self.rng.uniform(150, 800), 2), merchant, mcc,
                                self.rng.choice(FOREIGN), "ECOM", False, pattern)]
        raise ValueError(pattern)

    def generate(self, cards: int = 300, days: int = 30, fraud_share: float = 0.1) -> list[Transaction]:
        if fraud_share > 0 and days < MIN_DAYS_WITH_FRAUD:
            raise ValueError(f"days must be at least {MIN_DAYS_WITH_FRAUD} when fraud is injected "
                             f"(fraud starts after 7 days of normal history), got {days}")
        txns = []
        for c in range(cards):
            card = f"C{c:05d}"
            home = self.rng.choice(COUNTRIES)
            avg = self.rng.uniform(15, 80)
            for d in range(days):
                txns += self._normal_day(card, self.start + timedelta(days=d), home, avg)
            if self.rng.random() < fraud_share:
                # inject after at least a week of normal history
                when = self.start + timedelta(days=self.rng.randint(7, days - 1), hours=self.rng.randint(0, 23))
                txns += self._inject(self.rng.choice(PATTERNS), card, when, home, avg)
        txns.sort(key=lambda t: (t.timestamp, t.txn_id))
        return txns
