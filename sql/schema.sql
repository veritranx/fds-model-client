-- Scored log table schema for ML inference gateway
CREATE TABLE IF NOT EXISTS scored_log (
    id                      BIGSERIAL       PRIMARY KEY,

    -- Transaction identifiers
    transaction_id          TEXT            NOT NULL,
    customer_id             TEXT,
    merchant_id             TEXT,
    device_id               TEXT,

    -- Transaction amounts & balances
    amount                  DOUBLE PRECISION,
    currency                TEXT            DEFAULT 'USD',
    old_balance             DOUBLE PRECISION,
    new_balance             DOUBLE PRECISION,
    balance_delta_check     DOUBLE PRECISION,
    credit_limit            DOUBLE PRECISION,
    credit_utilization      DOUBLE PRECISION,
    credit_score            DOUBLE PRECISION,

    -- Time features
    transaction_hour        INTEGER,
    transaction_dow         INTEGER,
    is_weekend              INTEGER,
    is_holiday              INTEGER,
    month                   INTEGER,
    quarter                 INTEGER,

    -- Merchant / Category / Channel
    mcc_code                TEXT,
    mcc_category            TEXT,
    merchant_sector         TEXT,
    payment_rail            TEXT,
    transaction_status      TEXT,

    -- Channel & Device signals
    is_international        INTEGER,
    is_round_amount         INTEGER,
    device_type             TEXT,
    device_os               TEXT,
    trusted_device_count    INTEGER,
    new_device_flag         INTEGER,

    -- Geography & Account Context
    city                    TEXT,
    country                 TEXT,
    distance_from_home_km   DOUBLE PRECISION,
    account_type            TEXT,
    customer_segment        TEXT,
    account_age_days        DOUBLE PRECISION,
    transaction_velocity_1h DOUBLE PRECISION,

    -- Model Outputs & Audit
    is_fraud                BOOLEAN         NOT NULL,
    fraud_probability       DOUBLE PRECISION NOT NULL,
    certainty_pct           DOUBLE PRECISION,
    risk_level              TEXT,
    decision                TEXT,
    model_version           TEXT,
    inference_latency_ms    DOUBLE PRECISION,
    scored_at               TIMESTAMPTZ     NOT NULL DEFAULT NOW()
);

-- Migration-safe additions for existing tables shared with fds-ai-model
ALTER TABLE scored_log ADD COLUMN IF NOT EXISTS decision TEXT;
ALTER TABLE scored_log ADD COLUMN IF NOT EXISTS inference_latency_ms DOUBLE PRECISION;

CREATE INDEX IF NOT EXISTS idx_scored_log_transaction_id ON scored_log (transaction_id);
CREATE INDEX IF NOT EXISTS idx_scored_log_scored_at ON scored_log (scored_at DESC);
CREATE INDEX IF NOT EXISTS idx_scored_log_risk_level ON scored_log (risk_level);
