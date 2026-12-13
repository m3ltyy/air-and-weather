CREATE SCHEMA IF NOT EXISTS ops;
CREATE SCHEMA IF NOT EXISTS landing;
CREATE SCHEMA IF NOT EXISTS stg;
CREATE SCHEMA IF NOT EXISTS core;
CREATE TABLE ops.collection (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    started_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE ops.load (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    started_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    status text NOT NULL CHECK (status IN ('running','complete','failed')),
    counts jsonb NOT NULL DEFAULT '{}'
);
CREATE TABLE landing.record (
    hash text PRIMARY KEY,
    load_id bigint NOT NULL REFERENCES ops.load,
    source text NOT NULL,
    fetched_at timestamptz NOT NULL,
    payload jsonb NOT NULL
);
CREATE TABLE stg.reject (
    hash text PRIMARY KEY,
    load_id bigint NOT NULL REFERENCES ops.load,
    reason text NOT NULL,
    payload jsonb NOT NULL
);
CREATE TABLE core.country (code text PRIMARY KEY, name text NOT NULL);
CREATE TABLE core.location (
    id bigint PRIMARY KEY,
    country_code text NOT NULL REFERENCES core.country,
    name text,
    latitude double precision CHECK (latitude BETWEEN -90 AND 90),
    longitude double precision CHECK (longitude BETWEEN -180 AND 180)
);
CREATE TABLE core.parameter (id bigint PRIMARY KEY, name text NOT NULL, unit text NOT NULL);
CREATE TABLE core.sensor (
    id bigint PRIMARY KEY,
    location_id bigint NOT NULL REFERENCES core.location,
    parameter_id bigint NOT NULL REFERENCES core.parameter
);
CREATE TABLE stg.observation (
    sensor_id bigint NOT NULL,
    measured_at timestamptz NOT NULL,
    value double precision NOT NULL,
    original_unit text NOT NULL,
    fetched_at timestamptz NOT NULL,
    PRIMARY KEY (sensor_id, measured_at)
);
CREATE TABLE core.observation (
    sensor_id bigint NOT NULL REFERENCES core.sensor,
    measured_at timestamptz NOT NULL,
    value double precision NOT NULL,
    fetched_at timestamptz NOT NULL,
    dq_flag text,
    PRIMARY KEY (sensor_id, measured_at)
);
CREATE INDEX observation_time ON core.observation (measured_at);
