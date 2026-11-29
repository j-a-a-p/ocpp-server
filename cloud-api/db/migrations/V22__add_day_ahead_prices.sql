-- Day-ahead electricity prices of the Dutch bidding zone, in periods of 15 minutes (since 1 October 2025 the
-- market prices per quarter hour; a day has 92, 96 or 100 periods, the last two on daylight saving days).
-- The cloud API retrieves them once a day from Energy-Charts. starts_at is the UTC start of the period, the
-- price is in EUR/MWh as published. Stored once: a retrieval that finds a period already stored leaves it alone.
CREATE TABLE day_ahead_prices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    starts_at DATETIME NOT NULL UNIQUE,
    price_eur_mwh REAL NOT NULL,
    fetched_at DATETIME NOT NULL DEFAULT (CURRENT_TIMESTAMP)
);

-- The price strategy: one row (id 1), set by management. The price components are what is added on top of the
-- market price, per kWh, so that the price shown and the price paid are realistic. Prices here exclude VAT;
-- VAT is added on top of the sum, in vat_percent (21 in the Netherlands). fixed_monthly_eur is shown, not
-- added to the price per kWh.
CREATE TABLE price_strategy (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    strategy TEXT NOT NULL DEFAULT 'fixed_tariff' CHECK (strategy IN ('fixed_tariff', 'day_ahead')),
    energy_target_kwh REAL NOT NULL DEFAULT 0 CHECK (energy_target_kwh >= 0),
    deadline_time TEXT NOT NULL DEFAULT '07:00' CHECK (deadline_time GLOB '[0-2][0-9]:[0-5][0-9]'),
    markup_eur_kwh REAL NOT NULL DEFAULT 0 CHECK (markup_eur_kwh >= 0),
    energy_tax_eur_kwh REAL NOT NULL DEFAULT 0 CHECK (energy_tax_eur_kwh >= 0),
    grid_fee_eur_kwh REAL NOT NULL DEFAULT 0 CHECK (grid_fee_eur_kwh >= 0),
    fixed_monthly_eur REAL NOT NULL DEFAULT 0 CHECK (fixed_monthly_eur >= 0),
    vat_percent REAL NOT NULL DEFAULT 21 CHECK (vat_percent >= 0),
    updated_at DATETIME NOT NULL DEFAULT (CURRENT_TIMESTAMP)
);

INSERT INTO price_strategy (id) VALUES (1);

-- The maximum charging power of each station, as the station controller reports it when the station connects.
-- The optimizer uses it as the upper limit of each period.
CREATE TABLE station_max_power (
    station_id TEXT PRIMARY KEY,
    max_power_kw REAL NOT NULL CHECK (max_power_kw > 0),
    reported_at DATETIME NOT NULL DEFAULT (CURRENT_TIMESTAMP)
);
