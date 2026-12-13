# fraudrules – explainable card fraud rules with a test suite

A small rule-based fraud detection engine for card payments, written in plain Python with SQLite reporting. It generates **synthetic** transactions with injected fraud patterns, runs a set of transparent rules over them, stores every decision and alert in a database, and reports how well each rule performs.

The focus is on what matters when rules are run in production: every alert says **which rule fired and why**, every threshold is configurable, and every rule is covered by boundary tests.

## Rules

| Rule | Fires when | Default score |
| --- | --- | --- |
| `high_amount` | amount ≥ 5× the card's own average (at least 5 earlier transactions, at least 200 EUR) | 40 |
| `velocity` | more than 5 transactions on one card within 10 minutes | 35 |
| `card_testing` | 3 or more online payments of ≤ 2 EUR within 30 minutes (stolen card numbers are often tested this way) | 45 |
| `impossible_travel` | card-present payments in two countries less than 2 hours apart | 50 |
| `no_3ds_high_risk_mcc` | online payment ≥ 100 EUR at a high-risk merchant category without 3-D Secure | 30 |

Scores of all alerts on a transaction are added up: **≥ 40 → REVIEW**, **≥ 80 → DECLINE**, otherwise APPROVE. Example alert reason: `card present in DE and US only 1.5 h apart`.

## Quick start

Python 3.10+, no third-party packages needed to run.

```bash
git clone https://github.com/maheen733/card-fraud-rules.git
cd card-fraud-rules
python -m fraudrules                       # 300 cards, 30 days, in-memory database
python -m fraudrules --db results.db       # keep the SQLite file for your own queries
python -m fraudrules --config configs/tuned.json
```

Options: `--cards`, `--days`, `--fraud-share`, `--seed`, `--review-at`, `--decline-at`, `--config`, `--db`.

## Example result and tuning

With the default seed (42), the run produces 18,220 transactions, 41 of them labelled as injected fraud. The synthetic data also contains legitimate but unusual behaviour (big planned purchases, real trips abroad, webshops without 3-D Secure), so the rules produce false positives as they would on real data.

| Configuration | Flagged | Precision | Recall | False positives |
| --- | --- | --- | --- | --- |
| Default rules | 137 | 0.255 | 0.854 | 102 |
| [`configs/tuned.json`](configs/tuned.json) | 100 | 0.35 | 0.854 | 65 |

The `rule_performance` report showed that `high_amount` caused most false positives (precision 0.18). Raising its multiplier from 5× to 8× and lowering the weight of `no_3ds_high_risk_mcc` cut false positives by about a third without losing recall in this dataset. The `missed_by_pattern` report shows the remaining misses are the **first** tiny payments of a card-testing burst, which a per-transaction rule cannot see in advance.

These numbers describe this synthetic dataset only and say nothing about real-world fraud rates.

## SQL reports

Results are stored in two tables (`transactions`, `alerts`; see [`sql/schema.sql`](sql/schema.sql)). The reports in [`sql/reports.sql`](sql/reports.sql) are plain SQL and can be run in any SQLite client or connected to a BI tool such as Power BI:

- `outcomes`: approve / review / decline split
- `rule_performance`: hits and precision per rule
- `missed_by_pattern`: labelled fraud that was approved, by pattern
- `daily_review_load`: manual review workload per day

## Tests

```bash
pip install -e ".[dev]"
pytest -q
```

31 tests, including boundary tests for every rule (exactly at the threshold, just below, outside the time window), per-card history, rejection of out-of-order transactions, configuration errors (unknown rules and misspelled parameters), precision/recall calculation, database constraints and the CLI. GitHub Actions runs the suite on Python 3.10 and 3.12.

## Project structure

```
fraudrules/model.py      Transaction, Alert, Decision
fraudrules/rules.py      the five rules and config loading
fraudrules/engine.py     runs rules in time order, keeps per-card history, evaluation
fraudrules/generate.py   synthetic data with labelled fraud patterns
fraudrules/db.py         SQLite storage and named SQL reports
sql/                     schema and report queries
configs/tuned.json       example tuned configuration
tests/                   pytest suite
```

## Disclaimer

All data is randomly generated. The rules are generic textbook patterns for learning purposes; they do not reproduce any bank's or vendor's actual rule set.

## License

MIT
