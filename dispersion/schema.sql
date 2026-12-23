-- Run index and per-case results. Safe to run more than once.
CREATE TABLE IF NOT EXISTS runs (
    run_id          text PRIMARY KEY,
    guidance        text        NOT NULL,
    seed            bigint      NOT NULL,
    n_cases         integer     NOT NULL CHECK (n_cases > 0),
    violating_cases integer     NOT NULL,
    case_hash       text        NOT NULL,   -- fingerprint of the settings that decide the cases
    config          jsonb       NOT NULL,
    summary         jsonb       NOT NULL,
    loaded_at       timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS cases (
    run_id            text    NOT NULL REFERENCES runs ON DELETE CASCADE,
    case_id           integer NOT NULL,
    -- dispersed inputs
    thrust_scale      double precision NOT NULL,
    isp_scale         double precision NOT NULL,
    cd_scale          double precision NOT NULL,
    wind_e_mps        double precision NOT NULL,
    wind_n_mps        double precision NOT NULL,
    mass_kg           double precision NOT NULL,
    x0_m              double precision NOT NULL,
    y0_m              double precision NOT NULL,
    z0_m              double precision NOT NULL,
    vx0_mps           double precision NOT NULL,
    vy0_mps           double precision NOT NULL,
    vz0_mps           double precision NOT NULL,
    -- outputs
    touch_x_m         double precision NOT NULL,
    touch_y_m         double precision NOT NULL,
    miss_m            double precision NOT NULL,
    touchdown_mps     double precision NOT NULL,
    fuel_kg           double precision NOT NULL,
    flight_time_s     double precision NOT NULL,
    max_tilt_deg      double precision NOT NULL,
    max_q_pa          double precision NOT NULL,
    landed            boolean NOT NULL,
    out_of_propellant boolean NOT NULL,
    -- which limits the case broke, using the limits stored with the run
    v_miss              boolean NOT NULL,
    v_touchdown_speed   boolean NOT NULL,
    v_out_of_propellant boolean NOT NULL,
    v_not_landed        boolean NOT NULL,
    flagged boolean GENERATED ALWAYS AS
        (v_miss OR v_touchdown_speed OR v_out_of_propellant OR v_not_landed) STORED,
    PRIMARY KEY (run_id, case_id)
);

-- Flagged cases are rare, so an index over only those rows stays tiny and serves the violations query.
CREATE INDEX IF NOT EXISTS cases_flagged ON cases (run_id, miss_m DESC, case_id) WHERE flagged;
