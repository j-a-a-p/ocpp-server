# Data model

The database is one SQLite file. The **cloud API** owns the schema: it is created by the Flyway migrations in
`cloud-api/db/migrations` and described by the SQLAlchemy models in `cloud-api/models.py`. The **station controller**
(`station-controller/models.py`) opens the same database with a smaller copy of the models: it only declares the columns
it reads or writes.

All timestamps are UTC. Foreign keys are enforced (`PRAGMA foreign_keys=ON`).

> This file is kept up to date by the Cursor rule `.cursor/rules/data-model.mdc`. Update it in the same change as
> any change to the models or migrations.
>
> Last migration covered: **V29**.

## Entity relationship diagram

```mermaid
erDiagram
    LOCATIONS ||--o{ HOUSEHOLDS : "is lived in by"
    HOUSEHOLDS ||--o{ RESIDENTS : "has members"
    RESIDENTS ||--o{ AUTH_SESSIONS : "signs in from"
    RESIDENTS ||--o{ CARDS : "owns"
    CARDS ||--o{ CHARGE_TRANSACTIONS : "starts"
    CHARGE_TRANSACTIONS ||--o{ POWER_LOGS : "records"

    LOCATIONS {
        integer id PK
        text street_name
        text house_number
        text house_number_suffix
        text zip_code
        text city
        text description
    }

    HOUSEHOLDS {
        integer id PK
        integer location_id FK
        date start_date
        date end_date
    }

    RESIDENTS {
        integer id PK
        text full_name
        text email UK
        text status "invited | active"
        text roles "comma separated: manager, resident"
        integer household_id FK
        boolean is_main_member
        text invite_token UK
        datetime invite_expires_at
        text login_token UK
        datetime login_expires_at
    }

    AUTH_SESSIONS {
        integer id PK
        integer resident_id FK
        text token_id UK "JWT jti"
        text device_name
        datetime created
        datetime last_used_at
        datetime expires_at
    }

    CARDS {
        text rfid PK
        text name
        integer resident_id FK
        boolean enabled
        datetime onboarding_expires_at "trial of a card added from the portal"
    }

    CHARGE_TRANSACTIONS {
        integer id PK
        text station_id "OCPP station id, no FK"
        text rfid FK
        datetime created
        real final_energy_kwh
    }

    POWER_LOGS {
        integer id PK
        integer charge_transaction_id FK
        datetime created
        real power_kw
        real energy_kwh
    }

    REFUSED_CARDS {
        integer id PK
        text rfid "not a FK: the card is unknown or refused"
        text station_id
        datetime created
    }

    STATION_CONNECTIONS {
        integer id PK
        text station_id "no FK"
        datetime connected_at
        datetime last_seen_at
        datetime disconnected_at
    }

    PRICES {
        integer id PK
        text price_type "normaal | dal"
        real total_price_eur_kwh "incl. energy tax and VAT"
        real energy_tax_eur_kwh
        real vat_percent
        date end_date
        datetime created
    }

    CHARGING_PROFILES {
        integer id PK
        text name
        text profile_type "max_current"
        text status "Draft | Active | Inactive"
        decimal max_current
        datetime created_at
        datetime updated_at
    }

    DAY_AHEAD_PRICES {
        integer id PK
        datetime starts_at UK "UTC start of a 15 minute period"
        real price_eur_mwh
        datetime fetched_at
    }

    ENERGY_PRICE_VERSIONS {
        integer id PK
        datetime valid_from UK "UTC start of a 15 minute period; the version applies until the next one"
        text price_type "legacy, not read: see PRICING_STRATEGY_SCHEDULE"
        real energy_target_kwh
        text deadline_time "HH:MM, local time"
        real markup_eur_kwh
        real energy_tax_eur_kwh
        real vat_percent
        datetime created
    }

    STATION_MAX_POWER {
        text station_id PK "OCPP station id, no FK"
        real max_power_kw
        datetime reported_at
    }

    SETTINGS {
        integer id PK "always 1"
        real petrol_price_eur_liter
        datetime updated_at
    }

    PRICING_STRATEGIES {
        text code PK "normaal_dal | day_ahead_15min"
        integer enabled "0 or 1; management switches a strategy on or off"
        datetime updated_at
    }

    PRICING_STRATEGY_SCHEDULE {
        integer id PK
        text strategy "normaal_dal | day_ahead_15min"
        date start_date UK "first local (Dutch) day the strategy is in force"
        datetime created
    }
```

`charge_transactions.station_id`, `refused_cards.station_id` and `station_connections.station_id` all hold the same
OCPP station id, but there is no `stations` table: stations are not stored, only what they did.
`refused_cards`, `station_connections`, `prices`, `charging_profiles`, `locations`, `day_ahead_prices`, `energy_price_versions`, `station_max_power`, `settings`, `pricing_strategies` and `pricing_strategy_schedule` have no foreign keys of their own.
`auth_sessions.resident_id` references `residents` and is deleted with the resident.

## Tables

### `locations`

A place where a household can live: an address, a description such as "Unit A", or both. Locations are fixed and
maintained by management (`/locations` endpoints, manager only). Every household is connected to one.

The display label is made from what is filled in and is concise: street and number (`Hoofdstraat 12 A`), the description
alone (`Unit A`), or both (`Hoofdstraat 12 A, Unit A`). Zip code and city are secondary information.

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | INTEGER | no | PK, autoincrement |
| `street_name` | TEXT | yes | |
| `house_number` | TEXT | yes | needs a street name |
| `house_number_suffix` | TEXT | yes | needs a house number |
| `zip_code` | TEXT | yes | needs a street name |
| `city` | TEXT | yes | needs a street name |
| `description` | TEXT | yes | |

Constraints: a location has a street name or a description (`CHECK`). Indexes: `idx_locations_identity` is unique on the
case-insensitive street name, house number, suffix and description, so the same location cannot be added twice.

### `households`

One tenancy at a location, with a start date, an optional end date and one main member. Setting `end_date` ends the
residency for the whole household.

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | INTEGER | no | PK, autoincrement |
| `location_id` | INTEGER | yes | FK to `locations.id`. The database allows null (V21 could not add a NOT NULL column to a table with rows), the application always sets it |
| `start_date` | DATE | yes | before this date the household is `upcoming` |
| `end_date` | DATE | yes | after this date the household is `ended` |

Indexes: `idx_households_location (location_id)`.

The address columns of V20 (`street_name`, `house_number`, `house_number_suffix`, `zip_code`, `city`) were dropped by V21; the address lives on `locations`.

### `residents`

An account: a manager, a resident, or both. Despite the name this is the user table.

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | INTEGER | no | PK, autoincrement |
| `full_name` | TEXT | no | |
| `email` | TEXT | no | unique |
| `status` | TEXT | no | `invited` or `active` (`ResidentStatus`) |
| `invite_token` | TEXT | yes | unique in the model |
| `invite_expires_at` | DATETIME | yes | |
| `login_token` | TEXT | yes | unique (`idx_residents_login_token`) |
| `login_expires_at` | DATETIME | yes | |
| `roles` | TEXT | no | default `''`; comma separated role names, see `Role` (`manager`, `resident`) |
| `household_id` | INTEGER | yes | FK to `households.id` |
| `is_main_member` | INTEGER (bool) | no | default 0; the first resident of a household, receives invoices and can invite members |

Indexes: `idx_residents_email (email)`, `idx_residents_login_token (login_token)` unique,
`idx_residents_household (household_id)`,
`idx_households_one_main_member (household_id) WHERE is_main_member = 1` unique (at most one main member per household).

Legacy columns that are still in the table but no longer used (cleared by V20; the address lives on `locations`, linked from `households`, since V21):
`reference`, `street_name`, `house_number`, `house_number_suffix`, `zip_code`, `city`, `household_head_id`.

### `auth_sessions`

One device that is signed in. The auth cookie is a JWT whose `jti` is `token_id`, so a phone and a laptop each have their own row and either one can be signed out on its own. A cookie from before this table existed is turned into a row on its first request, keeping that cookie's expiry.

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | INTEGER | no | PK, autoincrement |
| `resident_id` | INTEGER | no | FK to `residents.id`, `ON DELETE CASCADE` |
| `token_id` | TEXT | no | unique; the JWT `jti` |
| `device_name` | TEXT | no | from the User-Agent, for example "Chrome on Windows" |
| `created` | DATETIME | no | when the device signed in |
| `last_used_at` | DATETIME | no | touched at most every few minutes |
| `expires_at` | DATETIME | no | the same moment the JWT expires |

Indexes: `idx_auth_sessions_token_id (token_id)` unique, `idx_auth_sessions_resident_id (resident_id)`.

### `cards`

An RFID card of a resident.

| Column | Type | Null | Notes |
|---|---|---|---|
| `rfid` | TEXT | no | PK |
| `name` | TEXT | no | display name |
| `resident_id` | INTEGER | yes | FK to `residents.id`, `ON DELETE RESTRICT` |
| `enabled` | INTEGER (bool) | no | default 1; a manager can switch a card off, it then cannot start a charge |
| `onboarding_expires_at` | DATETIME | yes | UTC; added by V27. A card that a resident adds from the portal (`POST /cards/add_card/{station_id}`) is on trial for 10 minutes: this is the moment the trial ends. NULL for a card that is not on trial |

A card on trial must be used for a charge before `onboarding_expires_at`. The cloud API ends the trial in
`offboard_expired_cards` (`cloud-api/onboarding.py`), which runs every 15 seconds and whenever a station authenticates a card
or a resident lists their cards: a card with a charge gets `onboarding_expires_at` NULL and stays, a card whose time is up
without a charge is deleted. The resident can then add it again when a station refuses it.

Indexes: `idx_cards_resident_id (resident_id)`.

### `charge_transactions`

One charge, started with a card at a station.

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | INTEGER | no | PK, autoincrement |
| `station_id` | TEXT | no | |
| `rfid` | TEXT | no | FK to `cards.rfid`, `ON DELETE RESTRICT` |
| `created` | DATETIME | yes | default now |
| `final_energy_kwh` | REAL | yes | |

Indexes: `ix_charge_transactions_rfid (rfid)`, `idx_charge_transactions_created (created)`.

### `power_logs`

Meter values of a charge, over time.

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | INTEGER | no | PK, autoincrement |
| `charge_transaction_id` | INTEGER | no | FK to `charge_transactions.id`, `ON DELETE CASCADE` |
| `created` | DATETIME | yes | default now |
| `power_kw` | REAL | no | |
| `energy_kwh` | REAL | no | |

Indexes: `idx_power_logs_transaction_created (charge_transaction_id, created)`, `idx_power_logs_created (created)`.

### `refused_cards`

A card that a station refused. Used to let a resident add a card by presenting it at a station.

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | INTEGER | no | PK, autoincrement |
| `rfid` | TEXT | no | |
| `station_id` | TEXT | no | |
| `created` | DATETIME | yes | default now |

Indexes: `idx_refused_cards_station_created (station_id, created)`.

### `station_connections`

One WebSocket connection of a station, written by the station controller. A row without `disconnected_at` is open:
the station is connected now, or it was when the station controller stopped (`last_seen_at` tells the two apart).

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | INTEGER | no | PK, autoincrement |
| `station_id` | TEXT | no | |
| `connected_at` | DATETIME | no | default now |
| `last_seen_at` | DATETIME | no | default now; last message (heartbeat) |
| `disconnected_at` | DATETIME | yes | |

Indexes: `idx_station_connections_station_connected (station_id, connected_at)`,
`idx_station_connections_open (station_id) WHERE disconnected_at IS NULL`.

### `prices`

The tariffs per kWh: normaal and dal. Dal is the weekend and every day from 21:00 to 07:00 (Dutch time), normaal is the
rest. Each row holds the total price per kWh including energy tax and VAT, and the two taxes in it, so the net price
(excluding both) is calculated for every price type: `net = total / (1 + vat_percent / 100) - energy_tax_eur_kwh`.
The active price is the row with no `end_date` or a future one (kept to one row per type by the application).
Tariffs change about once a year. Replaces the former `charging_costs` table, whose rows were migrated by V23.

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | INTEGER | no | PK, autoincrement |
| `price_type` | TEXT | no | `normaal` or `dal` (`PriceType`) |
| `total_price_eur_kwh` | REAL | no | total per kWh, including energy tax and VAT; above 0 |
| `energy_tax_eur_kwh` | REAL | no | default 0; energy tax per kWh, excluding VAT |
| `vat_percent` | REAL | no | default 21 |
| `end_date` | DATE | yes | |
| `created` | DATETIME | yes | default now |

Indexes: `idx_prices_type_end_date (price_type, end_date)`.

### `charging_profiles`

A charging limit, for example a maximum current.

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | INTEGER | no | PK, autoincrement |
| `name` | VARCHAR(255) | no | |
| `profile_type` | VARCHAR(50) | no | `max_current` (`ProfileType`) |
| `status` | VARCHAR(20) | no | default `Draft`; `Draft`, `Active` or `Inactive` (`ProfileStatus`) |
| `max_current` | DECIMAL(5,2) | yes | for the `max_current` type |
| `created_at` | TIMESTAMP WITH TIME ZONE | yes | default now |
| `updated_at` | TIMESTAMP WITH TIME ZONE | yes | default now, updated on change |

Indexes: `idx_charging_profiles_type (profile_type)`, `idx_charging_profiles_status (status)`.

### `day_ahead_prices`

The day-ahead market price of the Dutch bidding zone, retrieved once a day from Energy-Charts. The market prices per
15 minutes, so a day has 96 periods (92 or 100 on daylight saving days). Stored once: a retrieval that finds a period
already stored leaves it alone. This is the precise log of the market prices: the markup, energy tax and VAT are added when a price is read (see `energy_price_versions`), so they are not stored here.

Besides today and tomorrow, the history is filled in: at startup and once a day the days since the first charge
(oldest `power_logs.created`) that do not have all their periods are retrieved, so every charge can be compared with the
market price of its time (the Analysis pages). Until 2025-10-01 the market priced per hour; such an hourly price is
stored as the same price for each of the four periods in that hour. Days that Energy-Charts has no prices of stay empty.

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | INTEGER | no | PK, autoincrement |
| `starts_at` | DATETIME | no | unique; UTC start of the period |
| `price_eur_mwh` | REAL | no | the price as published, in EUR/MWh |
| `fetched_at` | DATETIME | no | default now |

Indexes: the unique constraint on `starts_at`.

### `energy_price_versions`

The settings of the day-ahead strategy, as versions. The markup, energy tax and VAT are added to the day-ahead market
price of `day_ahead_prices` when it is read; the markup and energy tax exclude VAT, and VAT is added over both. The energy
target and deadline are for the day-ahead plan. Which strategy is used is not a setting of a version but is decided per
day, see `pricing_strategy_schedule`. `price_type` is legacy: it is still in the table (V29 left it alone) but nothing
reads it anymore.

A version applies from `valid_from` (UTC, the start of a 15 minute period) until the next version's `valid_from`. So each
day-ahead period is priced with the settings that applied when it started, and the history of the settings is kept:
- Saving changed settings adds a version from the start of the current 15 minute period. Saving the same settings adds nothing.
- Saving again within the same 15 minute period replaces that period's version, since no period was priced with it yet.
- The first version has `valid_from` 2000-01-01 00:00:00, so it covers every stored period. V24 turned the former
  single `energy_price` row into this version; the grid fee and the fixed monthly costs were removed earlier (V23).

The current settings are the version with the latest `valid_from`.

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | INTEGER | no | PK, autoincrement |
| `valid_from` | DATETIME | no | unique; UTC start of the 15 minute period the version applies from |
| `price_type` | TEXT | no | legacy, not read; default `normaal_dal`; `normaal_dal` or `day_ahead_15min` (`CHECK`). Replaced by `pricing_strategy_schedule` in V29 |
| `energy_target_kwh` | REAL | no | default 0; energy that must be ready by the deadline |
| `deadline_time` | TEXT | no | default `07:00`; `HH:MM`, local time |
| `markup_eur_kwh` | REAL | no | default 0; supplier margin, excluding VAT |
| `energy_tax_eur_kwh` | REAL | no | default 0; energy tax (energiebelasting), excluding VAT |
| `vat_percent` | REAL | no | default 21 |
| `created` | DATETIME | no | default now |

Indexes: the unique constraint on `valid_from`.

### `station_max_power`

The maximum charging power of each station in kW, as the station controller reports it when the station connects. The
day-ahead optimizer uses it as the upper limit per period.

| Column | Type | Null | Notes |
|---|---|---|---|
| `station_id` | TEXT | no | PK; the OCPP station id, no FK |
| `max_power_kw` | REAL | no | |
| `reported_at` | DATETIME | no | default now |

### `settings`

The general settings, one row with `id` 1 (`CHECK (id = 1)`), added by V26. The API creates the row with the defaults
when it is missing. Everybody who is signed in can read it (`GET /settings/`), a manager changes it (`PUT /settings/`).

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | INTEGER | no | PK; always 1 |
| `petrol_price_eur_liter` | REAL | no | default 2.0, above 0; the price of a liter of petrol. The resident portal uses it to show what the charged energy would have cost in a petrol car |
| `updated_at` | DATETIME | no | default now |

### `pricing_strategies`

The pricing strategies that management allows, one row per strategy, added by V28 with both enabled. A manager switches a
strategy on or off (`GET /pricing-strategies/`, `PUT /pricing-strategies/{code}`). Rules, enforced by the API:
- The strategy in force today (see `pricing_strategy_schedule`), and a strategy that a switch is scheduled to, cannot be
  switched off (409).
- A strategy that is off cannot be scheduled (409).
- A missing row counts as enabled; the API creates it.

| Column | Type | Null | Notes |
|---|---|---|---|
| `code` | TEXT | no | PK; `normaal_dal` or `day_ahead_15min` (`CHECK`) |
| `enabled` | INTEGER | no | default 1; 0 or 1 (`CHECK`) |
| `updated_at` | DATETIME | no | default now; the last time the flag changed |

### `pricing_strategy_schedule`

From which day each pricing strategy is in use, added by V29. One row is a switch to a strategy from `start_date` on.
The strategy in force on a (local, Dutch) day is the row with the latest `start_date` on or before that day; a day before
the first row gets the first row. A row with a `start_date` after today is a scheduled switch.

The strategy of a day decides how the energy of that day is priced (`PriceLookup` in `crud.py`, used for every cost):
- `normaal_dal`: the normaal or dal tariff of the time of day (`prices`).
- `day_ahead_15min`: the market price of the 15 minute period of the measurement (`day_ahead_prices`) with the markup,
  energy tax and VAT of the `energy_price_versions` row that applied when the period started. A period without a stored
  market price falls back to the tariff, so energy is never free because a price is missing.

The API (`/pricing-strategies/schedule`, manager only) keeps these rules:
- A switch starts tomorrow or later, so energy that was charged already is not priced again. A switch that has started
  cannot be cancelled.
- The strategy has to be enabled in `pricing_strategies`, and has to differ from the strategy in force the day before.
- Scheduling a day that already has a switch replaces it; a scheduled switch that no longer changes anything (it equals
  the one before it) is removed.

V29 filled it from the history of `energy_price_versions.price_type`: one row for every change, the first one from
2000-01-01, later ones on the date of the version (UTC plus one hour, so late evening versions get the Dutch date). The
migrated database starts with `normaal_dal` from 2000-01-01 when it never changed.

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | INTEGER | no | PK, autoincrement |
| `strategy` | TEXT | no | `normaal_dal` or `day_ahead_15min` (`CHECK`) |
| `start_date` | DATE | no | unique; the first local day the strategy is in force |
| `created` | DATETIME | no | default now |

Indexes: `idx_pricing_strategy_schedule_start_date` (unique, on `start_date`).

## Deleting data

- A card cannot be deleted while a charge refers to it, and a resident cannot be deleted while a card refers to
  them (`ON DELETE RESTRICT`).
- Deleting a resident deletes that resident's auth sessions (`ON DELETE CASCADE`).
- Deleting a charge deletes its power logs (`ON DELETE CASCADE`).
- A location cannot be deleted while a household refers to it (the API answers 409).

## Differences in the station controller models

`station-controller/models.py` declares the same tables, but only the columns the station controller uses:

- `households`: only `id`, `start_date`, `end_date`.
- `cards`: without `name` and `onboarding_expires_at`.
- Not declared: `locations`, `prices`, `charging_profiles`, `day_ahead_prices`, `energy_price_versions`, `auth_sessions`, `settings`, `pricing_strategies`, `pricing_strategy_schedule`.
- `station_max_power`: declared in full (the station controller writes it).
- `residents`, `charge_transactions`, `power_logs`, `refused_cards`, `station_connections` match the cloud API models.
