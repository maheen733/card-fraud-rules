CREATE TABLE IF NOT EXISTS transactions (
    txn_id     TEXT PRIMARY KEY,
    card_id    TEXT NOT NULL,
    ts         TEXT NOT NULL,          -- ISO 8601
    amount     REAL NOT NULL CHECK (amount > 0),
    merchant   TEXT NOT NULL,
    mcc        TEXT NOT NULL,
    country    TEXT NOT NULL,
    channel    TEXT NOT NULL CHECK (channel IN ('POS', 'ECOM')),
    three_ds   INTEGER NOT NULL,
    label      TEXT NOT NULL,          -- '' = normal, otherwise injected fraud pattern
    score      INTEGER NOT NULL,
    outcome    TEXT NOT NULL CHECK (outcome IN ('APPROVE', 'REVIEW', 'DECLINE'))
);

CREATE TABLE IF NOT EXISTS alerts (
    txn_id  TEXT NOT NULL REFERENCES transactions(txn_id),
    rule    TEXT NOT NULL,
    score   INTEGER NOT NULL,
    reason  TEXT NOT NULL,
    PRIMARY KEY (txn_id, rule)
);

CREATE INDEX IF NOT EXISTS idx_txn_card_ts ON transactions(card_id, ts);
