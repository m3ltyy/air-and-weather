ALTER TABLE core.country ADD COLUMN source_code text;
UPDATE core.country SET source_code=code;
ALTER TABLE core.country ALTER COLUMN source_code SET NOT NULL;
ALTER TABLE stg.reject ADD COLUMN checked_at timestamptz;
ALTER TABLE stg.reject ADD COLUMN check_result text;
ALTER TABLE stg.reject ADD COLUMN resolved_at timestamptz;
CREATE TABLE core.weather_point (
    location_id bigint PRIMARY KEY REFERENCES core.location,
    latitude double precision NOT NULL CHECK (latitude BETWEEN -90 AND 90),
    longitude double precision NOT NULL CHECK (longitude BETWEEN -180 AND 180)
);
CREATE TABLE stg.weather_current (
    location_id bigint NOT NULL REFERENCES core.weather_point,
    measured_at timestamptz NOT NULL,
    fetched_at timestamptz NOT NULL,
    interval_seconds integer NOT NULL CHECK (interval_seconds > 0),
    temperature_c double precision,
    relative_humidity_pct double precision CHECK (relative_humidity_pct BETWEEN 0 AND 100),
    precipitation_mm double precision CHECK (precipitation_mm >= 0),
    wind_speed_ms double precision CHECK (wind_speed_ms >= 0),
    wind_direction_deg double precision CHECK (wind_direction_deg BETWEEN 0 AND 360),
    model_latitude double precision NOT NULL CHECK (model_latitude BETWEEN -90 AND 90),
    model_longitude double precision NOT NULL CHECK (model_longitude BETWEEN -180 AND 180),
    PRIMARY KEY (location_id, measured_at)
);
CREATE TABLE core.weather_current (LIKE stg.weather_current INCLUDING ALL);
ALTER TABLE core.weather_current ADD FOREIGN KEY (location_id) REFERENCES core.weather_point;
CREATE SCHEMA mart;
CREATE VIEW mart.latest_air AS
SELECT DISTINCT ON (o.sensor_id) o.*, l.id AS location_id, l.name AS location_name,
       l.country_code, l.latitude, l.longitude
FROM core.observation o JOIN core.sensor s ON s.id=o.sensor_id
JOIN core.location l ON l.id=s.location_id
ORDER BY o.sensor_id,o.measured_at DESC;
CREATE VIEW mart.latest_weather AS
SELECT DISTINCT ON (location_id) * FROM core.weather_current
ORDER BY location_id,measured_at DESC;
