-- DST Airlines | PostgreSQL 16 | Gold 2026
-- Installation initiale dans une base de test isolée après validation Silver.
-- Les clés métier uniques servent aux futurs INSERT ... ON CONFLICT.
-- IF NOT EXISTS ne migre pas une table existante de structure différente.
BEGIN;

CREATE SCHEMA IF NOT EXISTS dst_gold;

-- Conserver aussi les mouvements exclus, avec leur motif et sans cible.
CREATE TABLE IF NOT EXISTS dst_gold.gold_movements (
    movement_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source text NOT NULL CHECK (source = 'airfrance_klm'),
    airport text NOT NULL CHECK (airport = 'CDG'),
    direction text NOT NULL CHECK (direction IN ('arrival', 'departure')),
    target_date date NOT NULL CHECK (target_date BETWEEN DATE '2026-01-01' AND DATE '2026-12-31'),
    flight_id text NOT NULL CHECK (btrim(flight_id) <> ''),
    bronze_id text NOT NULL UNIQUE,
    airline text,
    flight_number text,
    departure_airport text,
    arrival_airport text,
    aircraft_type text,
    scheduled_utc timestamptz,
    actual_utc timestamptz,
    runway_utc timestamptz,
    delay_minutes double precision,
    is_delayed smallint GENERATED ALWAYS AS (
        CASE WHEN delay_minutes IS NULL THEN NULL
             WHEN delay_minutes > 15 THEN 1 ELSE 0 END
    ) STORED,
    is_eligible boolean NOT NULL,
    exclusion_reason text,
    weather_status text NOT NULL CHECK (weather_status IN
        ('complete', 'partial', 'missing', 'no_schedule')),
    weather_missing text[] NOT NULL,
    weather jsonb NOT NULL CHECK (jsonb_typeof(weather) = 'object'),
    opensky jsonb NOT NULL CHECK (
        jsonb_typeof(opensky) = 'object'
        AND opensky ?& ARRAY['import_status', 'match_status', 'candidate_count']
    ),
    transform_version text NOT NULL,
    silver_processed_at timestamptz NOT NULL,
    loaded_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (source, airport, direction, target_date, flight_id),
    UNIQUE (movement_id, is_delayed),
    CHECK (
        (is_eligible AND exclusion_reason IS NULL
         AND scheduled_utc IS NOT NULL AND actual_utc IS NOT NULL
         AND delay_minutes IS NOT NULL
         AND abs(delay_minutes - EXTRACT(EPOCH FROM (actual_utc - scheduled_utc)) / 60.0) < 0.000001)
        OR
        (NOT is_eligible AND exclusion_reason IS NOT NULL
         AND btrim(exclusion_reason) <> '' AND delay_minutes IS NULL)
    ),
    CHECK (NOT is_eligible OR
        CASE direction WHEN 'arrival' THEN arrival_airport ELSE departure_airport END
        IS NOT DISTINCT FROM 'CDG')
);

CREATE INDEX IF NOT EXISTS gold_movements_day_direction_idx
    ON dst_gold.gold_movements (target_date, direction);
CREATE INDEX IF NOT EXISTS gold_movements_schedule_idx
    ON dst_gold.gold_movements (scheduled_utc, direction);

-- Une ligne par mouvement éligible. La cible est réservée à l'apprentissage.
-- Les horaires réels, la météo observée et OpenSky restent dans gold_movements.
-- Les historiques devront être disponibles à decision_utc et calculés sans le vol courant.
CREATE TABLE IF NOT EXISTS dst_gold.gold_ml_features_v2 (
    movement_id bigint PRIMARY KEY,
    decision_utc timestamptz NOT NULL,
    scheduled_utc timestamptz NOT NULL,
    direction text NOT NULL CHECK (direction IN ('arrival', 'departure')),
    departure_airport text,
    arrival_airport text,
    scheduled_hour_utc smallint GENERATED ALWAYS AS
        (EXTRACT(HOUR FROM scheduled_utc AT TIME ZONE 'UTC')::smallint) STORED,
    scheduled_isodow_utc smallint GENERATED ALWAYS AS
        (EXTRACT(ISODOW FROM scheduled_utc AT TIME ZONE 'UTC')::smallint) STORED,
    scheduled_month_utc smallint GENERATED ALWAYS AS
        (EXTRACT(MONTH FROM scheduled_utc AT TIME ZONE 'UTC')::smallint) STORED,
    prior_route_flights integer CHECK (prior_route_flights >= 0),
    prior_route_avg_delay_minutes double precision,
    prior_route_delay_rate numeric(8,7) CHECK (prior_route_delay_rate BETWEEN 0 AND 1),
    is_delayed smallint NOT NULL CHECK (is_delayed IN (0, 1)),
    feature_version text NOT NULL,
    loaded_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK (decision_utc <= scheduled_utc),
    CHECK (COALESCE(prior_route_flights, 0) > 0 OR
           (prior_route_avg_delay_minutes IS NULL AND prior_route_delay_rate IS NULL)),
    FOREIGN KEY (movement_id, is_delayed)
        REFERENCES dst_gold.gold_movements (movement_id, is_delayed)
        DEFERRABLE INITIALLY DEFERRED
);

-- Journée de référence AF-KLM. Les exclusions restent dans le volume total.
-- Taux sous forme de fraction dans [0,1], NULL en l'absence de cible.
CREATE TABLE IF NOT EXISTS dst_gold.gold_daily_kpis (
    target_date date NOT NULL,
    direction text NOT NULL CHECK (direction IN ('arrival', 'departure')),
    total_movements integer NOT NULL CHECK (total_movements >= 0),
    eligible_movements integer NOT NULL CHECK (eligible_movements BETWEEN 0 AND total_movements),
    cancelled_movements integer NOT NULL CHECK (
        cancelled_movements BETWEEN 0 AND total_movements - eligible_movements
    ),
    delayed_movements integer NOT NULL CHECK (delayed_movements BETWEEN 0 AND eligible_movements),
    delay_rate numeric(8,7) GENERATED ALWAYS AS
        (delayed_movements::numeric / NULLIF(eligible_movements, 0)) STORED,
    avg_delay_minutes double precision,
    loaded_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (target_date, direction),
    CHECK ((eligible_movements = 0) = (avg_delay_minutes IS NULL))
);

-- Uniquement les trajets identifiés disposant de cibles calculables.
CREATE TABLE IF NOT EXISTS dst_gold.gold_route_stats (
    target_date date NOT NULL,
    direction text NOT NULL CHECK (direction IN ('arrival', 'departure')),
    departure_airport text NOT NULL CHECK (btrim(departure_airport) <> ''),
    arrival_airport text NOT NULL CHECK (btrim(arrival_airport) <> ''),
    eligible_movements integer NOT NULL CHECK (eligible_movements > 0),
    delayed_movements integer NOT NULL CHECK (delayed_movements BETWEEN 0 AND eligible_movements),
    delay_rate numeric(8,7) GENERATED ALWAYS AS
        (delayed_movements::numeric / NULLIF(eligible_movements, 0)) STORED,
    avg_delay_minutes double precision NOT NULL,
    median_delay_minutes double precision NOT NULL,
    loaded_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (target_date, direction, departure_airport, arrival_airport),
    CHECK ((direction = 'arrival' AND arrival_airport = 'CDG')
        OR (direction = 'departure' AND departure_airport = 'CDG'))
);

-- Trafic prévu du périmètre AF-KLM, regroupé par heure prévue à CDG.
-- Inclure les annulations programmées, exclure les segments non identifiables,
-- les trajets terrestres et les cas 2C incertains. Ne pas inventer d'heures absentes.
CREATE TABLE IF NOT EXISTS dst_gold.gold_hourly_traffic (
    scheduled_hour_utc timestamptz NOT NULL,
    direction text NOT NULL CHECK (direction IN ('arrival', 'departure')),
    scheduled_movements integer NOT NULL CHECK (scheduled_movements >= 0),
    loaded_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (scheduled_hour_utc, direction),
    CHECK (scheduled_hour_utc = date_trunc('hour', scheduled_hour_utc, 'UTC'))
);

COMMIT;
