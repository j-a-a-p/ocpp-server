-- The tariffs and the energy price settings, with the taxes split out so that prices can be compared like for like.
--
-- prices: the normaal and dal tariffs, one row per price and period of validity (changes about once a year).
--   normaal  the tariff on weekdays from 07:00 to 21:00 Dutch time (was charging_costs.kwh_price)
--   dal      the tariff in the weekend and from 21:00 to 07:00 (was charging_costs.kwh_price_dal)
-- Every row stores the total per kWh including energy tax and VAT, plus the energy tax and VAT percentage in it.
-- The net price (excluding both taxes) is calculated from those: net = total / (1 + vat / 100) - energy tax.
--
-- energy_price: the settings of the energy price, one row (id 1), replaces price_strategy. Grid fee and fixed
-- monthly costs are removed. price_type is 'normaal_dal' or 'day_ahead_15min'. The markup, energy tax and VAT
-- are added to the day-ahead market price, which stays in day_ahead_prices (the precise log, not changed here).
CREATE TABLE prices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    price_type TEXT NOT NULL CHECK (price_type IN ('normaal', 'dal')),
    end_date DATE,
    total_price_eur_kwh REAL NOT NULL CHECK (total_price_eur_kwh > 0),
    energy_tax_eur_kwh REAL NOT NULL DEFAULT 0 CHECK (energy_tax_eur_kwh >= 0),
    vat_percent REAL NOT NULL DEFAULT 21 CHECK (vat_percent >= 0),
    created DATETIME DEFAULT (CURRENT_TIMESTAMP)
);

CREATE INDEX idx_prices_type_end_date ON prices (price_type, end_date);

-- The current charging costs become normaal and dal prices. Their taxes were never entered: the energy tax starts
-- at 0 and the VAT at the Dutch 21%, so the net price is the price without VAT until management enters the energy
-- tax. Billing does not change: the total is what was charged.
INSERT INTO prices (price_type, end_date, total_price_eur_kwh, energy_tax_eur_kwh, vat_percent, created)
SELECT 'normaal', end_date, kwh_price, 0, 21, created FROM charging_costs;

-- A cost without a dal price had the normaal price all day; it gets no dal row and keeps doing so.
INSERT INTO prices (price_type, end_date, total_price_eur_kwh, energy_tax_eur_kwh, vat_percent, created)
SELECT 'dal', end_date, kwh_price_dal, 0, 21, created FROM charging_costs WHERE kwh_price_dal IS NOT NULL;

CREATE TABLE energy_price (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    price_type TEXT NOT NULL DEFAULT 'normaal_dal' CHECK (price_type IN ('normaal_dal', 'day_ahead_15min')),
    energy_target_kwh REAL NOT NULL DEFAULT 0 CHECK (energy_target_kwh >= 0),
    deadline_time TEXT NOT NULL DEFAULT '07:00' CHECK (deadline_time GLOB '[0-2][0-9]:[0-5][0-9]'),
    markup_eur_kwh REAL NOT NULL DEFAULT 0 CHECK (markup_eur_kwh >= 0),
    energy_tax_eur_kwh REAL NOT NULL DEFAULT 0 CHECK (energy_tax_eur_kwh >= 0),
    vat_percent REAL NOT NULL DEFAULT 21 CHECK (vat_percent >= 0),
    updated_at DATETIME NOT NULL DEFAULT (CURRENT_TIMESTAMP)
);

INSERT INTO energy_price (id, price_type, energy_target_kwh, deadline_time, markup_eur_kwh, energy_tax_eur_kwh, vat_percent, updated_at)
SELECT
    id,
    CASE strategy WHEN 'day_ahead' THEN 'day_ahead_15min' ELSE 'normaal_dal' END,
    energy_target_kwh,
    deadline_time,
    markup_eur_kwh,
    energy_tax_eur_kwh,
    vat_percent,
    updated_at
FROM price_strategy;

DROP TABLE price_strategy;
DROP TABLE charging_costs;
