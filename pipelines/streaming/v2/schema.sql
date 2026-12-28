-- Installation séparée sur la copie PostgreSQL de test uniquement.
BEGIN;
DO $guard$
BEGIN
    IF current_database() <> 'dst_gold_test' THEN
        RAISE EXCEPTION 'Base dst_gold_test requise';
    END IF;
END;
$guard$;

CREATE SCHEMA IF NOT EXISTS dst_streaming;

CREATE TABLE IF NOT EXISTS dst_streaming.predictions_v2 (
    event_key text NOT NULL CHECK (event_key ~ '^[0-9a-f]{64}$'),
    archive_id text NOT NULL CHECK (archive_id ~ '^[0-9]{8}T[0-9]{6}Z_[0-9a-f]{32}$'),
    movement_id bigint NOT NULL CHECK (movement_id > 0),
    target_date date NOT NULL CHECK (target_date BETWEEN DATE '2026-01-01' AND DATE '2026-12-31'),
    direction text NOT NULL CHECK (direction IN ('arrival', 'departure')),
    departure_airport text,
    arrival_airport text,
    scheduled_utc timestamptz NOT NULL,
    decision_utc timestamptz NOT NULL,
    feature_version text NOT NULL,
    horizon_minutes integer NOT NULL CHECK (horizon_minutes >= 0),
    classifier text NOT NULL CHECK (btrim(classifier) <> ''),
    regressor text NOT NULL CHECK (btrim(regressor) <> ''),
    is_delayed_prediction boolean NOT NULL,
    delay_probability double precision NOT NULL CHECK (delay_probability BETWEEN 0 AND 1),
    predicted_delay_minutes double precision NOT NULL CHECK (
        predicted_delay_minutes > '-Infinity'::double precision
        AND predicted_delay_minutes < 'Infinity'::double precision
    ),
    stored_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (event_key, archive_id),
    CHECK (scheduled_utc - decision_utc = horizon_minutes * INTERVAL '1 minute'),
    CHECK (
        CASE direction WHEN 'arrival' THEN arrival_airport ELSE departure_airport END
        IS NOT DISTINCT FROM 'CDG'
    )
);

CREATE INDEX IF NOT EXISTS predictions_v2_day_direction_idx
    ON dst_streaming.predictions_v2 (target_date, direction, movement_id);
COMMIT;
