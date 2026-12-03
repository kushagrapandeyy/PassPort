CREATE TABLE content_blob (
    blob_hash TEXT PRIMARY KEY,
    body_path TEXT NOT NULL,
    byte_size BIGINT NOT NULL CHECK (byte_size >= 0)
);
CREATE TABLE fetch_event (
    fetch_id TEXT PRIMARY KEY,
    blob_hash TEXT NOT NULL REFERENCES content_blob(blob_hash),
    source_id TEXT NOT NULL,
    url TEXT NOT NULL,
    requested_at TIMESTAMPTZ NOT NULL,
    response_received_at TIMESTAMPTZ NOT NULL,
    http_status INTEGER NOT NULL CHECK (http_status BETWEEN 100 AND 599),
    response_headers JSON NOT NULL,
    client_label TEXT NOT NULL,
    CHECK (response_received_at >= requested_at)
);
CREATE TABLE passport (
    passport_id TEXT PRIMARY KEY,
    yaml TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('draft', 'declared', 'reviewed')),
    declared_by TEXT,
    declared_at TIMESTAMPTZ,
    reviewed_by TEXT,
    reviewed_at TIMESTAMPTZ
);
CREATE TABLE series (
    series_id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    frequency TEXT NOT NULL,
    passport_id TEXT NOT NULL REFERENCES passport(passport_id)
);
CREATE TABLE observation (
    series_id TEXT REFERENCES series(series_id),
    period_start DATE,
    period_end DATE,
    value DOUBLE NOT NULL,
    unit TEXT NOT NULL,
    vintage_id TEXT,
    observed_at TIMESTAMPTZ,
    usable_from TIMESTAMPTZ NOT NULL,
    timing_policy TEXT NOT NULL,
    availability_basis TEXT NOT NULL
        CHECK (availability_basis IN ('verified', 'rule_based', 'assumed')),
    derived BOOLEAN NOT NULL,
    fetch_id TEXT NOT NULL REFERENCES fetch_event(fetch_id),
    PRIMARY KEY (series_id, period_start, period_end, vintage_id),
    CHECK (period_end >= period_start)
);
CREATE TABLE derivation_input (
    series_id TEXT NOT NULL,
    period_start DATE NOT NULL,
    period_end DATE NOT NULL,
    vintage_id TEXT NOT NULL,
    input_series_id TEXT NOT NULL,
    input_period_start DATE NOT NULL,
    input_period_end DATE NOT NULL,
    input_vintage_id TEXT NOT NULL,
    role TEXT NOT NULL,
    PRIMARY KEY (series_id, period_start, period_end, vintage_id,
                 input_series_id, input_period_start, input_period_end, input_vintage_id, role),
    FOREIGN KEY (series_id, period_start, period_end, vintage_id)
        REFERENCES observation(series_id, period_start, period_end, vintage_id),
    FOREIGN KEY (input_series_id, input_period_start, input_period_end, input_vintage_id)
        REFERENCES observation(series_id, period_start, period_end, vintage_id)
);
CREATE TABLE run (
    run_id TEXT PRIMARY KEY,
    started_at TIMESTAMPTZ NOT NULL,
    config JSON NOT NULL,
    code_version TEXT NOT NULL,
    run_status TEXT NOT NULL CHECK (run_status IN ('OK', 'BLOCKED', 'INVALID')),
    stat_outcome TEXT CHECK (stat_outcome IN
        ('INSUFFICIENT_DATA', 'INDICATIVE_ONLY', 'NO_EVIDENCE_OF_SKILL', 'SKILL_OBSERVED')),
    report_path TEXT,
    CHECK (run_status = 'OK' OR stat_outcome IS NULL)
);
