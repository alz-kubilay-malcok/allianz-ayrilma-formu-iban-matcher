-- ============================================================
-- IBAN Matcher - PostgreSQL DDL
-- Uygulama:  psql -U postgres -d iban_matcher -f 001_init.sql
-- ============================================================

-- Servis seviyesi request log
-- /predict ve /extract-pages istekleri otomatik loglanır
CREATE TABLE IF NOT EXISTS requests (
    id                  BIGSERIAL PRIMARY KEY,
    ts                  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    reference_key       TEXT        NOT NULL DEFAULT '',
    endpoint            TEXT        NOT NULL,
    file_base64         TEXT,
    file_size_bytes     INTEGER,
    distance_threshold  INTEGER,
    debug               BOOLEAN     DEFAULT FALSE,
    status              TEXT        NOT NULL,
    error_detail        TEXT,
    duration_ms         INTEGER,
    response_json       JSONB
);

CREATE INDEX IF NOT EXISTS idx_requests_ref    ON requests (reference_key);
CREATE INDEX IF NOT EXISTS idx_requests_ts     ON requests (ts);
CREATE INDEX IF NOT EXISTS idx_requests_status ON requests (status);
CREATE INDEX IF NOT EXISTS idx_requests_ep     ON requests (endpoint);

-- Workflow seviyesi event log
-- n8n workflow adımları /log endpoint'i ile loglanır
CREATE TABLE IF NOT EXISTS workflow_events (
    id              BIGSERIAL PRIMARY KEY,
    ts              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    reference_key   TEXT        NOT NULL,
    form_type       TEXT,
    step            TEXT        NOT NULL,
    status          TEXT        NOT NULL,
    detail          JSONB,
    duration_ms     INTEGER
);

CREATE INDEX IF NOT EXISTS idx_wf_events_ref  ON workflow_events (reference_key);
CREATE INDEX IF NOT EXISTS idx_wf_events_ts   ON workflow_events (ts);
CREATE INDEX IF NOT EXISTS idx_wf_events_step ON workflow_events (step);
CREATE INDEX IF NOT EXISTS idx_wf_events_ft   ON workflow_events (form_type);
