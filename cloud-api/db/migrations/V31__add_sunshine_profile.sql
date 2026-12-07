-- The sunshine charging profile: charge only in the hours that the sun shines.
--
-- Where the sun shines is looked up at the location in the settings (latitude and longitude, set by management).
-- Without a location the sunshine profile is not offered to residents.
ALTER TABLE settings ADD COLUMN latitude REAL CHECK (latitude IS NULL OR (latitude >= -90 AND latitude <= 90));
ALTER TABLE settings ADD COLUMN longitude REAL CHECK (longitude IS NULL OR (longitude >= -180 AND longitude <= 180));

-- The sunshine of every hour from today on, as the forecast of Open-Meteo gives it. The cloud API replaces the whole
-- table with every retrieval (a forecast changes), and empties it when the location is removed. The station controller
-- reads it to plan a charge.
--   starts_at          UTC start of the hour that the value is about
--   sunshine_seconds   how long the sun shone in that hour, 0 to 3600
CREATE TABLE sunshine_hours (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    starts_at DATETIME NOT NULL UNIQUE,
    sunshine_seconds REAL NOT NULL CHECK (sunshine_seconds >= 0 AND sunshine_seconds <= 3600),
    fetched_at DATETIME NOT NULL DEFAULT (CURRENT_TIMESTAMP)
);

-- The profile. Its one period (from midnight) is the power while the sun shines: the full 22 kW of the chargers.
-- Outside the sunshine hours the limit is 0. As in V30 the type and the status are the enum names.
INSERT INTO charging_profiles (name, profile_type, status, is_default)
VALUES ('sunshine', 'SUNSHINE', 'ACTIVE', 0);

INSERT INTO charging_profile_periods (profile_id, start_minute, limit_kw)
SELECT id, 0, 22 FROM charging_profiles WHERE name = 'sunshine';
