-- 0001: base tables (spec 02 section 1, P01).
-- schema_migrations itself is created by the runner before any migration.

CREATE TABLE house (
    house_id     INT PRIMARY KEY,
    ruleset      TEXT NOT NULL,
    faction      TEXT NOT NULL CHECK (faction IN ('alliance', 'horde', 'blackwater')),
    name         TEXT NOT NULL,
    cut_bps      INT NOT NULL CHECK (cut_bps >= 0),
    deposit_mult INT NOT NULL CHECK (deposit_mult > 0),
    enabled      BOOL NOT NULL DEFAULT true
);

INSERT INTO house (house_id, ruleset, faction, name, cut_bps, deposit_mult, enabled) VALUES
    (111, 'normal', 'alliance',   'Alliance',   500,  1, true),
    (114, 'normal', 'horde',      'Horde',      500,  1, true),
    (117, 'normal', 'blackwater', 'Blackwater', 1500, 5, true);

-- Key/value store for runtime settings and small state.
CREATE TABLE setting (
    key        TEXT PRIMARY KEY,
    value      JSONB NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT now()
);

-- One row per run of a scheduled or manual job.
CREATE TABLE job_run (
    job_run_id  BIGSERIAL PRIMARY KEY,
    job         TEXT NOT NULL,
    started_at  timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    status      TEXT NOT NULL DEFAULT 'running'
                CHECK (status IN ('running', 'ok', 'failed', 'skipped')),
    detail      JSONB,
    error       TEXT
);
CREATE INDEX job_run_job_started ON job_run (job, started_at DESC);

-- Results of diagnostics (FACTS.md section 6: D1 to D4) and of `fah verify`.
CREATE TABLE diagnostic (
    diagnostic_id BIGSERIAL PRIMARY KEY,
    name          TEXT NOT NULL,
    run_at        timestamptz NOT NULL DEFAULT now(),
    house_id      INT REFERENCES house (house_id),
    ok            BOOL,
    result        JSONB NOT NULL
);
CREATE INDEX diagnostic_name_run ON diagnostic (name, run_at DESC);
