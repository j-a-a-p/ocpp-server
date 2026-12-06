-- The pricing strategy in use is chosen per day: management sets from which day a strategy applies.
--
-- pricing_strategy_schedule: one row per switch. The strategy in force on a (local, Dutch) day is the row with the
--   latest start_date on or before that day; a day before the first row gets the first row. A row with a start_date
--   after today is a scheduled switch. The strategy of a day decides how the energy of that day is priced: the
--   fixed normaal and dal tariffs ('normaal_dal') or the day-ahead market price per 15 minutes ('day_ahead_15min').
--
-- Until now the strategy was the price_type of energy_price_versions. That column stays in the table but is no
-- longer read: the schedule replaces it. The schedule starts from the history of that column, one row for every
-- time it changed. The first row starts on 2000-01-01 like the first version, and the date of a later row is the
-- date of the version (UTC, moved one hour towards Dutch time).
CREATE TABLE pricing_strategy_schedule (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    strategy TEXT NOT NULL CHECK (strategy IN ('normaal_dal', 'day_ahead_15min')),
    start_date DATE NOT NULL,
    created DATETIME NOT NULL DEFAULT (CURRENT_TIMESTAMP)
);

-- One switch per start day.
CREATE UNIQUE INDEX idx_pricing_strategy_schedule_start_date ON pricing_strategy_schedule (start_date);

INSERT OR REPLACE INTO pricing_strategy_schedule (strategy, start_date)
SELECT
    price_type,
    CASE WHEN previous IS NULL THEN '2000-01-01' ELSE date(valid_from, '+1 hour') END
FROM (
    SELECT valid_from, price_type, LAG(price_type) OVER (ORDER BY valid_from, id) AS previous
    FROM energy_price_versions
)
WHERE previous IS NULL OR previous <> price_type
ORDER BY valid_from;

-- Without any version the default applies: the normaal and dal tariffs.
INSERT INTO pricing_strategy_schedule (strategy, start_date)
SELECT 'normaal_dal', '2000-01-01' WHERE NOT EXISTS (SELECT 1 FROM pricing_strategy_schedule);
