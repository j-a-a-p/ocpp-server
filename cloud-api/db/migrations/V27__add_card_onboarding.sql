-- A card that a resident adds from the portal (after the station refused it) is on trial: the resident must start a
-- charge with it within 10 minutes, otherwise the card is offboarded (deleted) and has to be added again.
--
-- onboarding_expires_at: UTC moment the trial ends. NULL for a card that is not on trial: a card registered by
--   management, a card of before this column existed, or a card that has been used for a charge.
ALTER TABLE cards ADD COLUMN onboarding_expires_at DATETIME;
