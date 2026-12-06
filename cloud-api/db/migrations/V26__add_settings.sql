-- General settings, one row (id 1).
--
-- petrol_price_eur_liter: what a liter of petrol costs. The resident portal uses it to show what the energy that a
--   resident charged would have cost in a petrol car. Starts at 2 euro per liter.
CREATE TABLE settings (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    petrol_price_eur_liter REAL NOT NULL DEFAULT 2.0 CHECK (petrol_price_eur_liter > 0),
    updated_at DATETIME NOT NULL DEFAULT (CURRENT_TIMESTAMP)
);

INSERT INTO settings (id, petrol_price_eur_liter) VALUES (1, 2.0);
