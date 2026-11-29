-- The energy price settings are versioned, like the tariffs. A version applies from valid_from (UTC, the start of a
-- 15 minute period) until the next version. A change of the settings adds a version, so each day-ahead period is
-- priced with the settings that applied when it started, and the history of the settings is kept.
--
-- The settings of energy_price become the first version. It applies from 2000-01-01, so it covers every stored
-- day-ahead period, including the ones from before any settings were entered.
CREATE TABLE energy_price_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    valid_from DATETIME NOT NULL,
    price_type TEXT NOT NULL DEFAULT 'normaal_dal' CHECK (price_type IN ('normaal_dal', 'day_ahead_15min')),
    energy_target_kwh REAL NOT NULL DEFAULT 0 CHECK (energy_target_kwh >= 0),
    deadline_time TEXT NOT NULL DEFAULT '07:00' CHECK (deadline_time GLOB '[0-2][0-9]:[0-5][0-9]'),
    markup_eur_kwh REAL NOT NULL DEFAULT 0 CHECK (markup_eur_kwh >= 0),
    energy_tax_eur_kwh REAL NOT NULL DEFAULT 0 CHECK (energy_tax_eur_kwh >= 0),
    vat_percent REAL NOT NULL DEFAULT 21 CHECK (vat_percent >= 0 AND vat_percent <= 100),
    created DATETIME NOT NULL DEFAULT (CURRENT_TIMESTAMP)
);

-- One version per start: saving twice within the same period replaces the version of that period.
CREATE UNIQUE INDEX idx_energy_price_versions_valid_from ON energy_price_versions (valid_from);

INSERT INTO energy_price_versions (valid_from, price_type, energy_target_kwh, deadline_time, markup_eur_kwh, energy_tax_eur_kwh, vat_percent, created)
SELECT '2000-01-01 00:00:00', price_type, energy_target_kwh, deadline_time, markup_eur_kwh, energy_tax_eur_kwh, vat_percent, updated_at
FROM energy_price
WHERE id = 1;

DROP TABLE energy_price;
