from datetime import datetime, timedelta

import pytest

from fraudrules.cli import main
from fraudrules.db import connect, load_reports, run_report, save
from fraudrules.engine import Engine, evaluate
from fraudrules.generate import Generator
from fraudrules.model import Transaction
from fraudrules.rules import (
    CardTestingRule,
    HighAmountRule,
    ImpossibleTravelRule,
    UnauthenticatedHighRiskRule,
    VelocityRule,
    rules_from_config,
)

T0 = datetime(2026, 3, 1, 12, 0)
_counter = iter(range(1, 10**6))


def txn(minutes=0, amount=20.0, channel="POS", country="DE", mcc="5411", three_ds=False, card="C1", label=""):
    return Transaction(f"T{next(_counter)}", card, T0 + timedelta(minutes=minutes), amount, "Shop", mcc,
                       country, channel, three_ds, label)


# --- individual rules: boundaries --------------------------------------------

class TestHighAmount:
    history = [txn(-i * 60, amount=50.0) for i in range(5, 0, -1)]  # average 50 EUR

    def test_fires_at_exact_multiplier(self):
        assert HighAmountRule().check(txn(amount=250.0), self.history) is not None

    def test_silent_just_below(self):
        assert HighAmountRule().check(txn(amount=249.99), self.history) is None

    def test_needs_enough_history(self):
        assert HighAmountRule().check(txn(amount=5000.0), self.history[:4]) is None

    def test_ignores_small_absolute_amounts(self):
        cheap_history = [txn(-i, amount=5.0) for i in range(5, 0, -1)]
        assert HighAmountRule().check(txn(amount=100.0), cheap_history) is None


class TestVelocity:
    def test_fires_on_sixth_transaction_in_window(self):
        history = [txn(i) for i in range(5)]
        assert VelocityRule().check(txn(9), history) is not None

    def test_fifth_transaction_is_allowed(self):
        history = [txn(i) for i in range(4)]
        assert VelocityRule().check(txn(9), history) is None

    def test_old_transactions_fall_out_of_window(self):
        history = [txn(i) for i in range(5)]
        assert VelocityRule().check(txn(10 + 4), history) is None  # window is (t-10min, t]


class TestCardTesting:
    def test_third_tiny_online_payment_fires(self):
        history = [txn(0, 1.0, "ECOM"), txn(2, 1.5, "ECOM")]
        alert = CardTestingRule().check(txn(4, 0.99, "ECOM"), history)
        assert alert is not None and "3 online payments" in alert.reason

    def test_card_present_is_ignored(self):
        history = [txn(0, 1.0, "POS"), txn(2, 1.5, "POS")]
        assert CardTestingRule().check(txn(4, 0.99, "POS"), history) is None

    def test_amount_above_limit_is_ignored(self):
        history = [txn(0, 1.0, "ECOM"), txn(2, 1.5, "ECOM")]
        assert CardTestingRule().check(txn(4, 2.01, "ECOM"), history) is None


class TestImpossibleTravel:
    def test_two_countries_within_two_hours(self):
        alert = ImpossibleTravelRule().check(txn(90, country="US"), [txn(0, country="DE")])
        assert alert is not None and "DE and US" in alert.reason

    def test_enough_time_passed(self):
        assert ImpossibleTravelRule().check(txn(120, country="US"), [txn(0, country="DE")]) is None

    def test_online_payments_do_not_count_as_location(self):
        history = [txn(0, country="DE"), txn(30, channel="ECOM", country="US")]
        assert ImpossibleTravelRule().check(txn(60, country="DE"), history) is None


class TestUnauthenticatedHighRisk:
    def test_fires_without_3ds(self):
        assert UnauthenticatedHighRiskRule().check(txn(amount=150, channel="ECOM", mcc="5732"), []) is not None

    def test_silent_with_3ds(self):
        rule = UnauthenticatedHighRiskRule()
        assert rule.check(txn(amount=150, channel="ECOM", mcc="5732", three_ds=True), []) is None

    def test_silent_for_normal_merchant(self):
        assert UnauthenticatedHighRiskRule().check(txn(amount=150, channel="ECOM", mcc="5411"), []) is None

    def test_fires_at_min_amount_and_silent_just_below(self):
        rule = UnauthenticatedHighRiskRule()
        assert rule.check(txn(amount=100.0, channel="ECOM", mcc="5732"), []) is not None
        assert rule.check(txn(amount=99.99, channel="ECOM", mcc="5732"), []) is None


# --- config -----------------------------------------------------------------

def test_config_overrides_and_disables():
    rules = rules_from_config({"velocity": {"max_count": 2}, "high_amount": {"enabled": False}})
    names = [r.name for r in rules]
    assert "high_amount" not in names
    assert next(r for r in rules if r.name == "velocity").max_count == 2


def test_config_rejects_unknown_rule():
    with pytest.raises(ValueError, match="unknown rule"):
        rules_from_config({"typo_rule": {}})


def test_config_rejects_unknown_parameter():
    with pytest.raises(ValueError, match="unknown parameter.*max_cnt"):
        rules_from_config({"velocity": {"max_cnt": 3}})


# --- engine -----------------------------------------------------------------

def test_engine_outcomes_follow_thresholds():
    engine = Engine([UnauthenticatedHighRiskRule(score=50), CardTestingRule(score=45)], review_at=40, decline_at=80)
    d = engine.process(txn(0, amount=150, channel="ECOM", mcc="5732"))
    assert d.score == 50 and engine.outcome(d) == "REVIEW"


def test_engine_keeps_history_per_card():
    engine = Engine([VelocityRule(max_count=1)])
    engine.process(txn(0, card="A"))
    d = engine.process(txn(1, card="B"))
    assert d.alerts == []
    d = engine.process(txn(2, card="A"))
    assert [a.rule for a in d.alerts] == ["velocity"]


def test_engine_rejects_out_of_order_transactions():
    engine = Engine()
    engine.process(txn(10))
    with pytest.raises(ValueError):
        engine.process(txn(5))


def test_engine_rejects_inverted_thresholds():
    with pytest.raises(ValueError):
        Engine(review_at=90, decline_at=50)


def test_run_sorts_input():
    engine = Engine([VelocityRule(max_count=1)])
    a, b = txn(0), txn(1)
    decisions = engine.run([b, a])
    assert [d.txn.txn_id for d in decisions] == [a.txn_id, b.txn_id]


def test_evaluate_counts():
    engine = Engine([UnauthenticatedHighRiskRule(score=50)])
    decisions = engine.run([
        txn(0, amount=150, channel="ECOM", mcc="5732", label="fraud", card="X"),  # TP
        txn(1, amount=150, channel="ECOM", mcc="5732", card="Y"),                 # FP
        txn(2, label="fraud", card="Z"),                                          # FN
        txn(3, card="W"),                                                         # TN
    ])
    assert evaluate(decisions, engine) == {"tp": 1, "fp": 1, "fn": 1, "tn": 1, "precision": 0.5, "recall": 0.5}


# --- generator, database and reports -----------------------------------------

def test_generator_rejects_too_few_days_for_fraud():
    with pytest.raises(ValueError, match="at least 8"):
        Generator(seed=1).generate(cards=5, days=7)
    assert Generator(seed=1).generate(cards=5, days=7, fraud_share=0)  # no fraud: short runs are fine
    assert Generator(seed=1).generate(cards=5, days=8, fraud_share=1)


def test_generator_is_reproducible():
    a = Generator(seed=7).generate(cards=20, days=10)
    b = Generator(seed=7).generate(cards=20, days=10)
    assert a == b
    assert a == sorted(a, key=lambda t: (t.timestamp, t.txn_id))


def test_database_and_reports():
    engine = Engine()
    decisions = engine.run(Generator(seed=1).generate(cards=50, days=14, fraud_share=0.3))
    con = connect()
    save(con, decisions, engine)
    assert con.execute("SELECT COUNT(*) FROM transactions").fetchone()[0] == len(decisions)
    assert con.execute("SELECT COUNT(*) FROM alerts").fetchone()[0] == sum(len(d.alerts) for d in decisions)
    assert set(load_reports()) == {"outcomes", "rule_performance", "missed_by_pattern", "daily_review_load"}
    cols, rows = run_report(con, "outcomes")
    assert cols == ["outcome", "transactions", "pct"]
    assert sum(r[1] for r in rows) == len(decisions)


def test_schema_rejects_invalid_channel():
    import sqlite3

    con = connect()
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("INSERT INTO transactions VALUES ('T','C','2026-01-01',1,'m','1','DE','ATM',0,'',0,'APPROVE')")


def test_cli_runs(tmp_path, capsys):
    db = tmp_path / "out.db"
    assert main(["--cards", "30", "--days", "10", "--db", str(db)]) == 0
    assert db.exists()
    assert "## rule_performance" in capsys.readouterr().out
