# Data model

The database is one SQLite file. The **cloud API** owns the schema: it is created by the Flyway migrations in
`cloud-api/db/migrations` and described by the SQLAlchemy models in `cloud-api/models.py`. The **station controller**
(`station-controller/models.py`) opens the same database with a smaller copy of the models: it only declares the columns
it reads or writes.

All timestamps are UTC. Foreign keys are enforced (`PRAGMA foreign_keys=ON`).

> This file is kept up to date by the Cursor rule `.cursor/rules/data-model.mdc`. Update it in the same change as
> any change to the models or migrations.
>
> Last migration covered: **V33**.

## Entity relationship diagram

```mermaid
erDiagram
    LOCATIONS ||--o{ HOUSEHOLDS : "is lived in by"
    HOUSEHOLDS ||--o{ RESIDENTS : "has members"
    RESIDENTS ||--o{ AUTH_SESSIONS : "signs in from"
    RESIDENTS ||--o{ CARDS : "owns"
    CARDS ||--o{ CHARGE_TRANSACTIONS : "starts"
    CHARGE_TRANSACTIONS ||--o{ POWER_LOGS : "records"
    CHARGE_TRANSACTIONS ||--o{ CHARGE_TRANSACTION_PROFILES : "ran on"
    CHARGING_PROFILES ||--o{ CHARGE_TRANSACTION_PROFILES : "used by"
    CHARGING_PROFILES ||--o{ CHARGING_PROFILE_PERIODS : "limits by time of day"
    CHARGING_PROFILES |o--o{ RESIDENTS : "selected by"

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
        integer charging_profile_id FK "null means the default profile"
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

    CHARGE_TRANSACTION_PROFILES {
        integer id PK "the lowest id of a charge is its starting profile"
        integer charge_transaction_id FK
        integer charging_profile_id FK
        datetime started_at "UTC, when the profile was sent to the charger"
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
        text profile_type "power_schedule | sunshine (max_current is legacy)"
        text status "Draft | Active | Inactive"
        decimal max_current "legacy, not read"
        integer is_default "1 for the profile used until a resident chooses"
        datetime created_at
        datetime updated_at
    }

    CHARGING_PROFILE_PERIODS {
        integer id PK
        integer profile_id FK
        integer start_minute "minutes after local midnight"
        real limit_kw "0 means no charging"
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
        real latitude "where the chargers are; null until set"
        real longitude
        datetime updated_at
    }

    SUNSHINE_HOURS {
        integer id PK
        datetime starts_at UK "UTC start of the hour"
        real irradiance_w_m2 "W/m², average of the hour"
        datetime fetched_at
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
`refused_cards`, `station_connections`, `prices`, `charging_profiles`, `locations`, `day_ahead_prices`, `energy_price_versions`, `station_max_power`, `settings`, `sunshine_hours`, `pricing_strategies` and `pricing_strategy_schedule` have no foreign keys of their own.
`auth_sessions.resident_id` references `residents` and is deleted with the resident.
`charge_transaction_profiles.charge_transaction_id` references `charge_transactions` and is deleted with the charge; `charge_transaction_profiles.charging_profile_id` references `charging_profiles` and blocks deleting the profile.
`residents.charging_profile_id` references `charging_profiles` and is cleared when that profile is deleted.
`charging_profile_periods.profile_id` references `charging_profiles` and the periods are deleted with the profile.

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
| `charging_profile_id` | INTEGER | yes | FK to `charging_profiles.id`, `ON DELETE SET NULL`. Empty means the default profile |

Indexes: `idx_residents_email (email)`, `idx_residents_login_token (login_token)` unique,
`idx_residents_household (household_id)`, `idx_residents_charging_profile (charging_profile_id)`,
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

### `charge_transaction_profiles`

The charging profiles a charge ran on, added by V33. The station controller adds a row when it sends the profile of the
resident to the charger: when the charge starts, and again when the resident switches profile during the charge.
**The row with the lowest `id` of a charge is its starting profile** (the API shows it as `starting_profile`); later
rows are the switches, in order. A charge that already runs on the profile of its latest row adds nothing, so the
hourly resend of the `sunshine` forecast is not a switch. The profile that is recorded is the one that was sent: a
resident on `sunshine` while there is no forecast gets the default profile, and the row names that one. Charges from
before V33 have no rows.

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | INTEGER | no | PK, autoincrement |
| `charge_transaction_id` | INTEGER | no | FK to `charge_transactions.id`, `ON DELETE CASCADE` |
| `charging_profile_id` | INTEGER | no | FK to `charging_profiles.id`, `ON DELETE RESTRICT` |
| `started_at` | DATETIME | no | default now (UTC); when the profile was sent to the charger |

Indexes: `idx_charge_transaction_profiles_transaction (charge_transaction_id, id)`, `idx_charge_transaction_profiles_profile (charging_profile_id)`.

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

A charging limit. The profiles are provided with the system: the migrations insert them, and nothing in the API or the
portals creates, changes or removes one (management only reads them, on the Profiles page). `power_schedule` is a
daily schedule of power limits, stored in `charging_profile_periods`. `sunshine` charges in proportion to the strength of the sun.
`max_current` (a cap on the current in amps) is a legacy type of the first version; rows of it that exist are left in
the table but are not read and not shown.

The migrations add three active profiles for the 22 kW chargers:
- `standard` (V30, the default): 11 kW (half power), and no charging between 16:00 and 22:00 local time. A resident who
  has not chosen charges with `standard`.
- `boost` (V30): 22 kW all day.
- `sunshine` (V31): one period of 22 kW, the power in full sun. The station controller scales it with `sunshine_hours`:
  about 800 W/m² (a clear midday) and anything stronger charge at 22 kW, half that sun charges at 11 kW, and no sun
  charges nothing. So around noon on a clear day the charge is at full power. Residents can only choose it once the
  location is set in `settings`. When there is no forecast for the current hour, a charge of a resident on `sunshine`
  follows the default profile.

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | INTEGER | no | PK, autoincrement |
| `name` | VARCHAR(255) | no | |
| `profile_type` | VARCHAR(50) | no | `power_schedule`, `sunshine` or the legacy `max_current` (`ProfileType`). Stored as the enum name in capitals |
| `status` | VARCHAR(20) | no | default `Draft`; `Draft`, `Active` or `Inactive` (`ProfileStatus`) |
| `max_current` | DECIMAL(5,2) | yes | legacy, for the `max_current` type. Not read |
| `is_default` | INTEGER | no | default 0; 1 for the profile used until a resident chooses. At most one row is 1 |
| `created_at` | TIMESTAMP WITH TIME ZONE | yes | default now |
| `updated_at` | TIMESTAMP WITH TIME ZONE | yes | default now, updated on change |

Indexes: `idx_charging_profiles_type (profile_type)`, `idx_charging_profiles_status (status)`,
`idx_charging_profiles_one_default (is_default) WHERE is_default = 1` unique.

### `charging_profile_periods`

One slice of a daily power schedule. The limit applies from `start_minute` (minutes after local midnight) until the
next slice, and the schedule repeats every day. `limit_kw` 0 means the car is not charged. The `sunshine` profile has
one slice, whose `limit_kw` is the power in full sun; its `start_minute` is not a time of day. The power of an hour
is that limit times the sun of the hour divided by 800 W/m², and never more than the limit.

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | INTEGER | no | PK, autoincrement |
| `profile_id` | INTEGER | no | FK to `charging_profiles.id`, `ON DELETE CASCADE` |
| `start_minute` | INTEGER | no | 0 up to but not including 1440. Unique per profile |
| `limit_kw` | REAL | no | 0 or more |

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
| `latitude` | REAL | yes | added by V31; -90 to 90. Where the chargers are. Empty until management sets it. The sunshine profile needs it |
| `longitude` | REAL | yes | added by V31; -180 to 180. Both or neither of latitude and longitude are set |
| `updated_at` | DATETIME | no | default now |

`PUT /settings/` changes only the fields that are sent. A new location empties `sunshine_hours` and fetches the
forecast of the new place; removing the location empties `sunshine_hours`.

### `sunshine_hours`

The sunshine forecast of the location in `settings`. V31 added the table with the seconds of sunshine of each hour;
V32 stores the sun's power instead, because the profile charges in proportion to it. The old rows were a cache, so
V32 drops them. The cloud API retrieves the forecast from Open-Meteo (`hourly=shortwave_radiation`, the average
shortwave radiation of the hour in W/m², no key needed) when the location is set, and again every 3 hours or when the
current hour is missing (`sunshine.py`). Every retrieval replaces all rows, so the table holds the latest forecast:
today and the two days after it. The station controller reads it to set the power of the `sunshine` profile.
Open-Meteo labels a value with the end of its hour; `starts_at` is the start.

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | INTEGER | no | PK, autoincrement |
| `starts_at` | DATETIME | no | unique; UTC start of the hour |
| `irradiance_w_m2` | REAL | no | 0 or more; average shortwave radiation of the hour, in W/m². About 800 is a clear midday |
| `fetched_at` | DATETIME | no | default now; when the forecast was retrieved |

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
- Deleting a charge deletes its power logs and the profiles it ran on (`ON DELETE CASCADE`).
- A charging profile that a charge ran on cannot be deleted (`charge_transaction_profiles`, `ON DELETE RESTRICT`).
- A location cannot be deleted while a household refers to it (the API answers 409).
- Deleting a charging profile clears `residents.charging_profile_id` (`ON DELETE SET NULL`) and deletes its periods
  (`ON DELETE CASCADE`). The API does not offer delete or any other change: the profiles are provided with the system.
- `sunshine_hours` has no foreign keys. Every retrieval deletes all rows and stores the new forecast; removing the
  location deletes them.

## Differences in the station controller models

`station-controller/models.py` declares the same tables, but only the columns the station controller uses:

- `households`: only `id`, `start_date`, `end_date`.
- `cards`: without `name` and `onboarding_expires_at`.
- `residents`: the columns the controller reads, including `charging_profile_id`. Not `is_main_member`.
- `charging_profiles`: only `id`, `name`, `profile_type`, `status`, `is_default` and the periods. The controller reads them to limit a charge.
- `charging_profile_periods`: declared in full.
- `sunshine_hours`: declared without `fetched_at`. The controller reads it for the sunshine profile.
- Not declared: `locations`, `prices`, `day_ahead_prices`, `energy_price_versions`, `auth_sessions`, `settings`, `pricing_strategies`, `pricing_strategy_schedule`.
- `station_max_power`: declared in full (the station controller writes it).
- `charge_transaction_profiles`: declared in full (the station controller writes it).
- `charge_transactions`, `power_logs`, `refused_cards`, `station_connections` match the cloud API models.
