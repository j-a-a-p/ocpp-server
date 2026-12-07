-- Daily charging profiles a resident can choose, and which one they use.
--
-- The chargers deliver 22 kW. "standard" is the base profile: half of that (11 kW), and no charging
-- between 16:00 and 22:00 local time. "boost" is the full 22 kW all day. standard is the default:
-- a resident who has not chosen yet charges with it.
--
-- A period is the limit in kW from start_minute (minutes after local midnight) until the next period.
-- limit_kw 0 means the car is not charged. The schedule repeats every day.
--
-- residents.charging_profile_id is the profile the resident picked. NULL means the default profile.
ALTER TABLE charging_profiles ADD COLUMN is_default INTEGER NOT NULL DEFAULT 0 CHECK (is_default IN (0, 1));

CREATE UNIQUE INDEX idx_charging_profiles_one_default ON charging_profiles(is_default) WHERE is_default = 1;

CREATE TABLE charging_profile_periods (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    profile_id INTEGER NOT NULL REFERENCES charging_profiles(id) ON DELETE CASCADE,
    start_minute INTEGER NOT NULL CHECK (start_minute >= 0 AND start_minute < 1440),
    limit_kw REAL NOT NULL CHECK (limit_kw >= 0),
    UNIQUE (profile_id, start_minute)
);

ALTER TABLE residents ADD COLUMN charging_profile_id INTEGER REFERENCES charging_profiles(id) ON DELETE SET NULL;

CREATE INDEX idx_residents_charging_profile ON residents(charging_profile_id);

-- profile_type and status are stored as the enum names (POWER_SCHEDULE, ACTIVE), which is what
-- SQLAlchemy writes. The API still shows the values power_schedule and Active.
INSERT INTO charging_profiles (name, profile_type, status, is_default)
VALUES ('standard', 'POWER_SCHEDULE', 'ACTIVE', 1);

INSERT INTO charging_profile_periods (profile_id, start_minute, limit_kw)
SELECT id, 0, 11 FROM charging_profiles WHERE name = 'standard';
INSERT INTO charging_profile_periods (profile_id, start_minute, limit_kw)
SELECT id, 960, 0 FROM charging_profiles WHERE name = 'standard';
INSERT INTO charging_profile_periods (profile_id, start_minute, limit_kw)
SELECT id, 1320, 11 FROM charging_profiles WHERE name = 'standard';

INSERT INTO charging_profiles (name, profile_type, status, is_default)
VALUES ('boost', 'POWER_SCHEDULE', 'ACTIVE', 0);

INSERT INTO charging_profile_periods (profile_id, start_minute, limit_kw)
SELECT id, 0, 22 FROM charging_profiles WHERE name = 'boost';
