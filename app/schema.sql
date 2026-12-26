CREATE TABLE IF NOT EXISTS users (
    id         TEXT NOT NULL PRIMARY KEY,
    created_at TEXT NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS quotes (
    id            TEXT NOT NULL PRIMARY KEY,
    user_id       TEXT NOT NULL REFERENCES users(id),
    amount_paise  INTEGER NOT NULL CHECK (amount_paise > 0),
    taxable_paise INTEGER NOT NULL CHECK (taxable_paise > 0),
    gst_paise     INTEGER NOT NULL CHECK (gst_paise >= 0),
    grams_e4      INTEGER NOT NULL CHECK (grams_e4 > 0),
    rate_paise    INTEGER NOT NULL CHECK (rate_paise > 0),
    price_source  TEXT NOT NULL,
    status        TEXT NOT NULL
                  CHECK (status IN ('OPEN','CONFIRMED','EXPIRED','SUPERSEDED','CANCELLED')),
    created_at    TEXT NOT NULL,
    expires_at    TEXT NOT NULL,
    CHECK (taxable_paise + gst_paise = amount_paise)
) STRICT;

CREATE UNIQUE INDEX IF NOT EXISTS one_open_quote_per_user
    ON quotes(user_id) WHERE status = 'OPEN';

CREATE TABLE IF NOT EXISTS transactions (
    id            TEXT NOT NULL PRIMARY KEY,
    user_id       TEXT NOT NULL REFERENCES users(id),
    source_type   TEXT NOT NULL CHECK (source_type IN ('QUOTE','SIP_INSTALMENT')),
    source_id     TEXT NOT NULL,
    amount_paise  INTEGER NOT NULL CHECK (amount_paise > 0),
    taxable_paise INTEGER NOT NULL CHECK (taxable_paise > 0),
    gst_paise     INTEGER NOT NULL CHECK (gst_paise >= 0),
    grams_e4      INTEGER NOT NULL CHECK (grams_e4 > 0),
    rate_paise    INTEGER NOT NULL CHECK (rate_paise > 0),
    created_at    TEXT NOT NULL,
    UNIQUE (source_type, source_id),
    CHECK (taxable_paise + gst_paise = amount_paise)
) STRICT;

-- The ledger is append-only. The insert trigger also stops INSERT OR REPLACE.
CREATE TRIGGER IF NOT EXISTS transactions_no_replace
BEFORE INSERT ON transactions
WHEN EXISTS (
    SELECT 1 FROM transactions
    WHERE id = NEW.id
       OR (source_type = NEW.source_type AND source_id = NEW.source_id)
)
BEGIN
    SELECT RAISE(ABORT, 'ledger is append-only: duplicate entry');
END;

CREATE TRIGGER IF NOT EXISTS transactions_no_update
BEFORE UPDATE ON transactions
BEGIN
    SELECT RAISE(ABORT, 'ledger is append-only');
END;

CREATE TRIGGER IF NOT EXISTS transactions_no_delete
BEFORE DELETE ON transactions
BEGIN
    SELECT RAISE(ABORT, 'ledger is append-only');
END;

CREATE TABLE IF NOT EXISTS sips (
    id            TEXT NOT NULL PRIMARY KEY,
    user_id       TEXT NOT NULL REFERENCES users(id),
    amount_paise  INTEGER NOT NULL CHECK (amount_paise > 0),
    frequency     TEXT NOT NULL CHECK (frequency IN ('daily','weekly','monthly')),
    start_date    TEXT NOT NULL,
    anchor_day    INTEGER NOT NULL,
    next_due_date TEXT NOT NULL,
    status        TEXT NOT NULL CHECK (status IN ('ACTIVE','PAUSED','CANCELLED')),
    created_at    TEXT NOT NULL,
    CHECK (
        (frequency = 'daily' AND anchor_day = 0)
        OR (frequency = 'weekly' AND anchor_day BETWEEN 0 AND 6)
        OR (frequency = 'monthly' AND anchor_day BETWEEN 1 AND 31)
    )
) STRICT;

CREATE UNIQUE INDEX IF NOT EXISTS one_live_sip_per_plan
    ON sips(user_id, amount_paise, frequency, anchor_day) WHERE status <> 'CANCELLED';

CREATE TABLE IF NOT EXISTS sip_instalments (
    id         TEXT NOT NULL PRIMARY KEY,
    sip_id     TEXT NOT NULL REFERENCES sips(id),
    due_date   TEXT NOT NULL,
    status     TEXT NOT NULL
               CHECK (status IN ('SUCCESS','PENDING_PRICE','SKIPPED_PRICE','SKIPPED_MISSED')),
    txn_id     TEXT REFERENCES transactions(id),
    updated_at TEXT NOT NULL,
    UNIQUE (sip_id, due_date),
    CHECK ((status = 'SUCCESS') = (txn_id IS NOT NULL))
) STRICT;

CREATE TABLE IF NOT EXISTS idempotency_keys (
    user_id       TEXT NOT NULL REFERENCES users(id),
    key           TEXT NOT NULL,
    operation     TEXT NOT NULL,
    request_hash  TEXT NOT NULL,
    response_json TEXT NOT NULL,
    created_at    TEXT NOT NULL,
    PRIMARY KEY (user_id, key)
) STRICT;

CREATE TABLE IF NOT EXISTS pending_actions (
    user_id      TEXT NOT NULL PRIMARY KEY REFERENCES users(id),
    type         TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    expires_at   TEXT NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS messages (
    user_id       TEXT NOT NULL REFERENCES users(id),
    message_id    TEXT NOT NULL,
    response_json TEXT NOT NULL,
    created_at    TEXT NOT NULL,
    PRIMARY KEY (user_id, message_id)
) STRICT;

-- What the customer asked for, so that a repeated request can be recognised.
CREATE TABLE IF NOT EXISTS quote_requests (
    quote_id TEXT NOT NULL PRIMARY KEY REFERENCES quotes(id),
    kind     TEXT NOT NULL CHECK (kind IN ('amount','grams')),
    units    INTEGER NOT NULL CHECK (units > 0)
) STRICT;

CREATE INDEX IF NOT EXISTS due_active ON sips(next_due_date) WHERE status = 'ACTIVE';
CREATE INDEX IF NOT EXISTS ledger_user ON transactions(user_id,created_at);

CREATE TABLE IF NOT EXISTS chat_turns (
    seq INTEGER PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    message_id TEXT,
    trace_id TEXT NOT NULL UNIQUE,
    input_text TEXT NOT NULL,
    response_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(user_id,message_id)
) STRICT;
CREATE INDEX IF NOT EXISTS chat_by_user ON chat_turns(user_id,seq);
