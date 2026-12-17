-- Preserve existing rows. Only provenance-backed rows become publicly visible.
ALTER TABLE clinics ADD COLUMN metadata_source_url TEXT;
ALTER TABLE clinics ADD COLUMN metadata_note TEXT NOT NULL DEFAULT '';
CREATE TABLE import_sources (
    key TEXT PRIMARY KEY,
    clinic_id BIGINT NOT NULL REFERENCES clinics(id),
    url TEXT NOT NULL,
    adapter TEXT NOT NULL,
    mode TEXT NOT NULL CHECK (mode IN ('manual','automatic','skipped')),
    policy JSONB NOT NULL,
    scope TEXT NOT NULL,
    last_success_at TIMESTAMPTZ,
    last_attempt_at TIMESTAMPTZ
);
ALTER TABLE offers ADD COLUMN import_source_key TEXT REFERENCES import_sources(key);
ALTER TABLE offers ADD COLUMN external_key TEXT;
ALTER TABLE offers ADD COLUMN category TEXT NOT NULL DEFAULT '';
ALTER TABLE offers ADD COLUMN price_kind TEXT NOT NULL DEFAULT 'exact'
    CHECK (price_kind IN ('exact','from','range','promotion','clarify'));
ALTER TABLE offers ADD COLUMN price_max_kzt INTEGER;
ALTER TABLE offers ADD COLUMN note TEXT NOT NULL DEFAULT '';
ALTER TABLE offers ADD COLUMN stale_reason TEXT NOT NULL DEFAULT '';
ALTER TABLE offers ADD COLUMN evidence TEXT NOT NULL DEFAULT '';
ALTER TABLE offers ADD CONSTRAINT verified_price_values CHECK (
    import_source_key IS NULL OR (
      external_key IS NOT NULL AND category <> '' AND evidence <> ''
      AND ((price_kind='clarify' AND price_kzt IS NULL AND price_max_kzt IS NULL)
        OR (price_kind<>'clarify' AND price_kzt IS NOT NULL AND price_kzt>=0
            AND ((price_kind='range' AND price_max_kzt IS NOT NULL AND price_max_kzt>=price_kzt)
              OR (price_kind<>'range' AND price_max_kzt IS NULL))))
    )
);
-- Different tariffs for one service must not overwrite each other.
ALTER TABLE offers DROP CONSTRAINT offers_clinic_id_service_id_source_url_key;
CREATE UNIQUE INDEX offers_import_identity ON offers(import_source_key, external_key);
CREATE INDEX offers_city_lookup ON clinics(city);
CREATE TABLE import_runs (
    id BIGSERIAL PRIMARY KEY,
    source_key TEXT NOT NULL REFERENCES import_sources(key),
    started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at TIMESTAMPTZ,
    status TEXT NOT NULL CHECK (status IN ('running','success','failed','skipped','unchanged')),
    message TEXT NOT NULL DEFAULT '',
    row_count INTEGER NOT NULL DEFAULT 0,
    content_hash TEXT,
    observed_at TIMESTAMPTZ
);
CREATE TABLE offer_history (
    id BIGSERIAL PRIMARY KEY,
    offer_id BIGINT NOT NULL REFERENCES offers(id),
    run_id BIGINT NOT NULL REFERENCES import_runs(id),
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    previous_value JSONB NOT NULL
);
