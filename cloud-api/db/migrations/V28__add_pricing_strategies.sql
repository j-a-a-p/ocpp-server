-- Which pricing strategies management allows.
--
-- pricing_strategies: one row per strategy, with an enabled flag. The strategy in use (the price_type of the newest
--   energy_price_versions row) must be enabled: management cannot switch the strategy in use off, and cannot switch to
--   a strategy that is off. A strategy that is off stays described and stored, it just cannot be chosen.
--   normaal_dal      the fixed normaal and dal tariffs (the prices table)
--   day_ahead_15min  the day-ahead market price per 15 minutes plus markup, energy tax and VAT
-- Both start enabled, so nothing changes for the strategy that is in use now.
CREATE TABLE pricing_strategies (
    code TEXT PRIMARY KEY CHECK (code IN ('normaal_dal', 'day_ahead_15min')),
    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    updated_at DATETIME NOT NULL DEFAULT (CURRENT_TIMESTAMP)
);

INSERT INTO pricing_strategies (code, enabled) VALUES ('normaal_dal', 1), ('day_ahead_15min', 1);
