-- The charging profiles that a charge ran on.
--
-- The station controller adds a row when it sends the profile of the resident to the charger: at the start of the
-- charge, and again when the resident switches profile during the charge. The first row (lowest id) is the starting
-- profile. The profile that is recorded is the one that was sent: a resident on `sunshine` while there was no
-- forecast gets the default profile, and that is what the row says.
--   started_at   UTC moment the profile was sent
-- Charges from before this migration have no rows: it is not known which profile they ran on.
CREATE TABLE charge_transaction_profiles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    charge_transaction_id INTEGER NOT NULL,
    charging_profile_id INTEGER NOT NULL,
    started_at DATETIME NOT NULL DEFAULT (CURRENT_TIMESTAMP),
    FOREIGN KEY (charge_transaction_id) REFERENCES charge_transactions (id) ON DELETE CASCADE,
    FOREIGN KEY (charging_profile_id) REFERENCES charging_profiles (id) ON DELETE RESTRICT
);

CREATE INDEX idx_charge_transaction_profiles_transaction ON charge_transaction_profiles (charge_transaction_id, id);
CREATE INDEX idx_charge_transaction_profiles_profile ON charge_transaction_profiles (charging_profile_id);
