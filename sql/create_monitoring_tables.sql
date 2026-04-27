-- =========================================================
-- TABLE 1 : historique des changements détectés sur les leads
-- =========================================================
CREATE TABLE IF NOT EXISTS lead_history (
    id SERIAL PRIMARY KEY,
    lead_id INTEGER NOT NULL REFERENCES leads(id) ON DELETE CASCADE,

    field_name TEXT NOT NULL,           -- ex: score, priorite, nb_avis, note_moyenne
    old_value TEXT,
    new_value TEXT,

    change_type TEXT NOT NULL,          -- ex: score_increase, priority_changed, website_added
    severity TEXT NOT NULL DEFAULT 'medium',  -- low | medium | high

    detected_at TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_lead_history_lead_id
    ON lead_history(lead_id);

CREATE INDEX IF NOT EXISTS idx_lead_history_detected_at
    ON lead_history(detected_at DESC);

CREATE INDEX IF NOT EXISTS idx_lead_history_change_type
    ON lead_history(change_type);

CREATE INDEX IF NOT EXISTS idx_lead_history_severity
    ON lead_history(severity);


-- =========================================================
-- TABLE 2 : notifications générées pour les commerciaux
-- =========================================================
CREATE TABLE IF NOT EXISTS notifications (
    id SERIAL PRIMARY KEY,
    lead_id INTEGER REFERENCES leads(id) ON DELETE CASCADE,

    title TEXT NOT NULL,
    message TEXT NOT NULL,
    level TEXT NOT NULL DEFAULT 'info',      -- info | warning | danger | success

    is_read BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_notifications_lead_id
    ON notifications(lead_id);

CREATE INDEX IF NOT EXISTS idx_notifications_created_at
    ON notifications(created_at DESC);

CREATE INDEX IF NOT EXISTS idx_notifications_is_read
    ON notifications(is_read);


-- =========================================================
-- TABLE 3 : suivi des exécutions du pipeline
-- =========================================================
CREATE TABLE IF NOT EXISTS pipeline_runs (
    id SERIAL PRIMARY KEY,

    run_type TEXT NOT NULL,                   -- full_pipeline | scraping | nlp | scoring | clustering
    status TEXT NOT NULL DEFAULT 'started',  -- started | success | failed

    started_at TIMESTAMP NOT NULL DEFAULT NOW(),
    finished_at TIMESTAMP,

    nb_leads_processed INTEGER DEFAULT 0,
    nb_changes_detected INTEGER DEFAULT 0,
    nb_notifications_generated INTEGER DEFAULT 0,

    notes TEXT
);

CREATE INDEX IF NOT EXISTS idx_pipeline_runs_started_at
    ON pipeline_runs(started_at DESC);

CREATE INDEX IF NOT EXISTS idx_pipeline_runs_status
    ON pipeline_runs(status);