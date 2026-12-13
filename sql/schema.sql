-- Scored log table schema for ML inference gateway
CREATE TABLE IF NOT EXISTS scored_log (
    id                      BIGSERIAL       PRIMARY KEY,

    -- Transaction identifiers
    transaction_id          TEXT            NOT NULL,
    customer_id             TEXT,
    merchant_id             TEXT,
    device_id               TEXT,

    -- Transaction amounts & balances
    amount                  DOUBLE PRECISION NOT NULL,
    currency                TEXT            DEFAULT 'USD',
    old_balance             DOUBLE PRECISION,
    new_balance             DOUBLE PRECISION,
    balance_delta_check     DOUBLE PRECISION,
    credit_limit            DOUBLE PRECISION,
    credit_utilization      DOUBLE PRECISION,
    credit_score            DOUBLE PRECISION,

    -- Time features
    transaction_hour        INTEGER         NOT NULL,
    transaction_dow         INTEGER         NOT NULL,
    is_weekend              INTEGER         NOT NULL,
    is_holiday              INTEGER         NOT NULL,
    month                   INTEGER         NOT NULL,
    quarter                 INTEGER         NOT NULL,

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
    risk_level              TEXT            NOT NULL,
    decision                TEXT,
    model_version           TEXT            NOT NULL,
    inference_latency_ms    DOUBLE PRECISION,
    scored_at               TIMESTAMPTZ     NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_scored_log_transaction_id ON scored_log (transaction_id);
CREATE INDEX IF NOT EXISTS idx_scored_log_scored_at ON scored_log (scored_at DESC);
CREATE INDEX IF NOT EXISTS idx_scored_log_risk_level ON scored_log (risk_level);
