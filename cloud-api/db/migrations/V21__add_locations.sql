-- Locations: the fixed places where households live, maintained by management. A location is an address, a
-- description (like 'Unit A'), or both. A household is connected to exactly one location.
CREATE TABLE locations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    street_name TEXT,
    house_number TEXT,
    house_number_suffix TEXT,
    zip_code TEXT,
    city TEXT,
    description TEXT,
    CHECK (street_name IS NOT NULL OR description IS NOT NULL)
);

-- Two locations are the same when street, number, suffix and description are the same, ignoring case.
CREATE UNIQUE INDEX idx_locations_identity ON locations (
    lower(coalesce(street_name, '')),
    lower(coalesce(house_number, '')),
    lower(coalesce(house_number_suffix, '')),
    lower(coalesce(description, ''))
);

-- Backfill: one location for every distinct street + house number + suffix that a household used.
INSERT INTO locations (street_name, house_number, house_number_suffix, zip_code, city)
SELECT MIN(street_name), MIN(house_number), MIN(house_number_suffix), MIN(zip_code), MIN(city)
FROM households
WHERE street_name IS NOT NULL
GROUP BY lower(street_name), lower(coalesce(house_number, '')), lower(coalesce(house_number_suffix, ''));

-- Households that never had an address get a location that management can rename.
INSERT INTO locations (description)
SELECT 'Unknown location'
WHERE EXISTS (SELECT 1 FROM households WHERE street_name IS NULL);

-- The column is nullable in the table (SQLite cannot add a NOT NULL column that references another table to a
-- table with rows). The model and the API require it.
ALTER TABLE households ADD COLUMN location_id INTEGER REFERENCES locations(id);

UPDATE households
SET location_id = (
    SELECT l.id FROM locations l
    WHERE l.street_name IS NOT NULL
      AND lower(l.street_name) = lower(households.street_name)
      AND lower(coalesce(l.house_number, '')) = lower(coalesce(households.house_number, ''))
      AND lower(coalesce(l.house_number_suffix, '')) = lower(coalesce(households.house_number_suffix, ''))
)
WHERE street_name IS NOT NULL;

UPDATE households
SET location_id = (SELECT id FROM locations WHERE street_name IS NULL AND description = 'Unknown location')
WHERE street_name IS NULL;

CREATE INDEX idx_households_location ON households(location_id);

-- The address now lives on locations: drop the legacy address columns and their index.
DROP INDEX IF EXISTS idx_households_address;
ALTER TABLE households DROP COLUMN street_name;
ALTER TABLE households DROP COLUMN house_number;
ALTER TABLE households DROP COLUMN house_number_suffix;
ALTER TABLE households DROP COLUMN zip_code;
ALTER TABLE households DROP COLUMN city;
