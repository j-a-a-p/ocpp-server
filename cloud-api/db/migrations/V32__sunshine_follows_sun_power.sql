-- The sunshine profile follows how strong the sun is, not only whether it shines.
--
-- sunshine_hours is a cache: the cloud API replaces every row on each retrieval, and empties the table when the
-- location is removed. The old rows (seconds of sunshine) are dropped and the table stores the sun's power instead.
--   irradiance_w_m2   average shortwave radiation of the hour, in W/m², as Open-Meteo forecasts it
DROP TABLE sunshine_hours;

CREATE TABLE sunshine_hours (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    starts_at DATETIME NOT NULL UNIQUE,
    irradiance_w_m2 REAL NOT NULL CHECK (irradiance_w_m2 >= 0),
    fetched_at DATETIME NOT NULL DEFAULT (CURRENT_TIMESTAMP)
);
