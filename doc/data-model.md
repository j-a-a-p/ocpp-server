# Data model

The database is one SQLite file. The **cloud API** owns the schema: it is created by the Flyway migrations in
`cloud-api/db/migrations` and described by the SQLAlchemy models in `cloud-api/models.py`. The **station controller**
(`station-controller/models.py`) opens the same database with a smaller copy of the models: it only declares the columns
it reads or writes.

All timestamps are UTC. Foreign keys are enforced (`PRAGMA foreign_keys=ON`).

> This file is kept up to date by the Cursor rule `.cursor/rules/data-model.mdc`. Update it in the same change as
> any change to the models or migrations.
>
> Last migration covered: **V21**.

## Entity relationship diagram

```mermaid
erDiagram
    LOCATIONS ||--o{ HOUSEHOLDS : "is lived in by"
    HOUSEHOLDS ||--o{ RESIDENTS : "has members"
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

    CARDS {
        text rfid PK
        text name
        integer resident_id FK
        boolean enabled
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

    CHARGING_COSTS {
        integer id PK
        decimal kwh_price "tariff normaal"
        decimal kwh_price_dal "tariff dal, null = same as normaal"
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
```

`charge_transactions.station_id`, `refused_cards.station_id` and `station_connections.station_id` all hold the same
OCPP station id, but there is no `stations` table: stations are not stored, only what they did.
`refused_cards`, `station_connections`, `charging_costs`, `charging_profiles` and `locations` have no foreign keys of their own.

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

### `cards`

An RFID card of a resident.

| Column | Type | Null | Notes |
|---|---|---|---|
| `rfid` | TEXT | no | PK |
| `name` | TEXT | no | display name |
| `resident_id` | INTEGER | yes | FK to `residents.id`, `ON DELETE RESTRICT` |
| `enabled` | INTEGER (bool) | no | default 1; a manager can switch a card off, it then cannot start a charge |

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

### `charging_costs`

The price per kWh, in two tariffs. Dal is the weekend and every day from 21:00 to 07:00 (Dutch time), normaal is the
rest. The active price is the row with no `end_date` or a future one (kept to one row by the application).

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | INTEGER | no | PK, autoincrement |
| `kwh_price` | DECIMAL(10,4) | no | tariff normaal |
| `kwh_price_dal` | DECIMAL(10,4) | yes | tariff dal; empty means the same as normaal |
| `end_date` | DATE | yes | |
| `created` | DATETIME | yes | default now |

Indexes: `idx_charging_costs_end_date (end_date)`.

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

## Deleting data

- A card cannot be deleted while a charge refers to it, and a resident cannot be deleted while a card refers to
  them (`ON DELETE RESTRICT`).
- Deleting a charge deletes its power logs (`ON DELETE CASCADE`).
- A location cannot be deleted while a household refers to it (the API answers 409).

## Differences in the station controller models

`station-controller/models.py` declares the same tables, but only the columns the station controller uses:

- `households`: only `id`, `start_date`, `end_date`.
- `cards`: without `name`.
- Not declared: `locations`, `charging_costs`, `charging_profiles`.
- `residents`, `charge_transactions`, `power_logs`, `refused_cards`, `station_connections` match the cloud API models.
