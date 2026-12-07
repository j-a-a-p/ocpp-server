# API Endpoints with Reverse Proxy

## Base URLs
- **Production**: `https://apt.aircokopen.nu/api/`
- **Development**: `http://localhost:8000/`

## Auth

Cookie authentication. A login creates one session for that device and leaves the others signed in.

- `POST /auth/request-access?email=&flow=resident|management` mails a login link.
- `POST /auth/login/{token}` sets the `auth_token` cookie for this device.
- `POST /auth/logout` signs out this device.
- `GET /auth/validate` returns the signed-in account. `?flow=management` also needs the manager role.
- `GET /auth/sessions` lists this account's devices: `id`, `device_name`, `created`, `last_used_at`, `is_current`. Most recently used first.
- `DELETE /auth/sessions/{id}` signs that device out (404 when it is not this account's). Signing out the current device also removes the cookie.

## Backup

- `POST /backup/` generates a consistent snapshot of the SQLite database (SQLite backup API, checked with `PRAGMA integrity_check`) and answers with it as a download (`cloud-YYYYMMDD-HHMMSS.db`). The snapshot is removed from the server after sending. Manager only.

## Settings

- `GET /settings/` returns the general settings: `petrol_price_eur_liter` (2.0 by default), `latitude` and `longitude` (where the chargers are, `null` until set) and `updated_at`. Any signed-in account.
- `PUT /settings/` saves the settings that are sent, the others stay as they are: `{ "petrol_price_eur_liter": 2.15 }` (must be above 0) and/or `{ "latitude": 52.37, "longitude": 4.89 }` (-90 to 90 and -180 to 180; both numbers, or both `null` to remove the location). A new location empties the stored sunshine hours and fetches the forecast of the new place from Open-Meteo in the background. Manager only.

## Charging profiles

The profiles (`standard`, `boost`, `sunshine`) are provided with the system, so there is no way to create, change or delete one. `sunshine` charges in proportion to the sun's power at the location in the settings (Open-Meteo, W/m²): about 800 W/m², a clear midday, is the full power of the profile, and a weaker hour charges less.

- `GET /charging-profiles/` and `GET /charging-profiles/{id}` (manager only) show a profile: `name`, `profile_type` (`power_schedule` or `sunshine`), `status`, `is_default`, `summary` (what it does, in words), `unavailable_reason` (why residents cannot choose it now, `null` when they can; `sunshine` needs the location in the settings) and `periods`.
- `GET /charging-profiles/mine` (resident) returns the profiles the resident can choose (`id`, `name`, `summary`) and `selected_id`, the one that applies now: the one they chose, or the default (`standard`). `sunshine` is only in the list when the location is set.
- `PUT /charging-profiles/mine` with `{ "profile_id": 3 }` (resident) chooses the profile for the resident's charges.

### Profiles of a charge

The station controller records the profile it sends to the charger: at the start of a charge, and again when the resident switches profile during the charge.

- Every charge from `GET /charge-transactions/my-transactions`, `GET /charge-transactions/` and `GET /charge-transactions/resident/{id}` has `profiles` (a list of `{ "profile_id", "name", "started_at" }`, in order, the starting profile first) and `starting_profile` (the name of the first one). Both are empty (`[]` and `null`) for charges from before the profiles were recorded.
- Every log from `GET /power-logs/` (manager only) has `starting_profile`, the profile its charge started on (`null` when not recorded).

## Pricing strategies (manager)

Management decides which pricing strategies can be used (`normaal_dal` and `day_ahead_15min`, both active at the start) and from
which day each one is in use. The strategy in force on a day (Dutch date) is the switch with the latest start day on or before it.

- `GET /pricing-strategies/` lists the strategies: `code`, `enabled`, `in_use` (in force today), `scheduled_from` (the day a scheduled switch to it starts, or `null`) and `updated_at`.
- `PUT /pricing-strategies/{code}` with `{ "enabled": false }` switches one off or on. Answers 409 for the strategy in force today and for a strategy that a switch is scheduled to.
- `GET /pricing-strategies/schedule` lists the switches, the latest start day first: `id`, `strategy`, `start_date`, `status` (`scheduled`, `current` or `past`) and `created`.
- `POST /pricing-strategies/schedule` with `{ "strategy": "day_ahead_15min", "start_date": "2026-12-14" }` (201) switches to a strategy from that day on. The day is tomorrow or later (400 otherwise). Answers 409 when the strategy is switched off, or when it is already the strategy in force the day before. A switch on a day that already has one replaces it.
- `DELETE /pricing-strategies/schedule/{id}` (204) cancels a scheduled switch. Answers 409 for a switch that has started, 404 for an unknown one.
- `GET /energy-price` shows `price_type`, the strategy in force today, read only. `PUT /energy-price` saves the day-ahead settings (target, deadline, margin, energy tax, VAT) and no longer takes a `price_type`.

**Usage costs follow the schedule.** Every cost (charge reports of management and residents) prices each measurement with the strategy of its day (Dutch time, the day starts at 00:00 local time): the normaal or dal tariff, or the market price of the 15 minute period with the margin, energy tax and VAT that applied when the period started. A day-ahead period without a stored market price is priced with the tariff.

## Analysis

The month by month analysis of the charged energy, from the real measurements (power logs). A measurement counts for the increase of the meter since the previous one of the same charge and belongs to the month (Dutch time) of the measurement. Only the past twelve months count, the current month included: months run from the first month with energy in that period until the current month, oldest first; a month without charges has zeros.

- `GET /analysis/strategy-costs` (manager only) prices the same energy of each month with each pricing strategy. `current_strategy` is the strategy in force today (`normaal_dal` or `day_ahead_15min`); `charges_from` is the day of the first charge; `day_ahead_prices_from` and `day_ahead_prices_until` are the first and last day with a stored market price. Each of `months` has `year`, `month`, `month_name`, `energy_kwh`, `normaal_dal_cost` (the normaal and dal tariffs), `day_ahead_cost` (the market price of the 15 minute period plus markup, energy tax and VAT of the energy price settings of that period), `billed_cost` (what the charge reports show: each day by the strategy in force then), `billed_strategy` (`normaal_dal`, `day_ahead_15min`, `mixed` when switched during the month, or `null` without energy) and `day_ahead_coverage` (0 to 1: the share of the energy that has a stored market price; the rest is priced with the tariff, so the cost of a month with less than 1 is less reliable). All costs include energy tax and VAT.
- `GET /analysis/usage` (any signed-in account) gives `current_strategy` and `months`; each month has `total_kwh` (all charges at the chargers, of every resident together), `my_kwh` and `my_cost` (the charges with the signed-in resident's own cards, priced as billed), `my_normaal_dal_cost` and `my_day_ahead_cost` (the same charges priced with each strategy). Nothing else about other residents is given.

The history of the day-ahead prices is retrieved in the background: at startup and once a day the days since the first charge without (complete) prices are fetched from Energy-Charts, 31 days per request with a pause in between and a wait when Energy-Charts says it is asked too often.

## Charging now

- `GET /charging-now` says whether the signed-in resident is charging (`charging`) and gives the price per kWh of the strategy in force today: `price_type` (`normaal_dal` or `day_ahead_15min`), `rate_eur_kwh` (null while the current day-ahead period is not stored) and `tariff` (`normaal` or `dal`, only for the normaal and dal strategy). A session counts as going on while a measurement, or the start, is less than two minutes old. Any signed-in account.

## Available GET Endpoints

### Residents Endpoints

1. **Get all residents** (with pagination)
   ```
   GET https://apt.aircokopen.nu/api/residents/
   GET https://apt.aircokopen.nu/api/residents/?skip=0&limit=100
   GET https://apt.aircokopen.nu/api/residents/?skip=10&limit=50
   ```

2. **Get specific resident by ID**
   ```
   GET https://apt.aircokopen.nu/api/residents/{resident_id}
   GET https://apt.aircokopen.nu/api/residents/1
   GET https://apt.aircokopen.nu/api/residents/123
   ```

   *Note: the residents endpoints below need the `manager` role, except the household member endpoints and activation.*

   **Invite** (manager): `POST /residents/` with
   ```json
   { "full_name": "Anna", "email": "anna@example.com", "roles": ["resident"],
     "location_id": 3 }
   ```
   A resident needs a `location_id` (answers 404 when the location does not exist). A manager who is not a resident needs no location.
   Residents are returned with `location_id` and a `location` object (see Locations below).

   **Edit** (manager): `PUT /residents/{resident_id}` with `full_name`, `roles` and the `location_id`. Answers 409 when it would remove the
   last active manager, or the resident role of someone who still has household members.

   **Invite again** (manager): `POST /residents/{resident_id}/send-invitation` mails a new invitation to an account that has not
   activated yet, also while the previous one is valid (its link stops working). Answers 400 for an account that is active.

   **The invitation mail follows the roles**: a resident gets the resident portal, a manager the management portal, someone with both
   gets both. Everybody activates through the same link; activating answers `{ "message": ..., "roles": [...] }` so the portal can
   send a manager who cannot charge on to the management portal.

   **Household members** (resident): `GET /residents/household-members` and `POST /residents/household-members` with
   `{ "full_name": "Bob", "email": "bob@example.com" }`. The member gets the location of the resident who invites.

### Locations Endpoints (manager)

Locations are fixed and maintained by management. A location is an address, a description such as "Unit A", or both; every
household is connected to one.

- `GET /locations/` lists the locations in display order, each with `id`, `street_name`, `house_number`, `house_number_suffix`,
  `zip_code`, `city`, `description`, `label`, `household_count` (every household that ever lived there) and `current_household_id`.
  The `label` is concise and depends on what is filled in: `Hoofdstraat 12 A`, `Unit A` or `Hoofdstraat 12 A, Unit A`.
  The app does not track occupancy; it tracks invitations. `invitation` is where the main member stands, of the household that lives
  there today, else of the one that moves in next: `active` (account activated), `invited` (invitation sent and still valid),
  `expired` (invitation sent, no longer valid) or `not_invited` (no household lives there or moves in; households that ended do not
  count). With an invitation the response has `main_member_id`, `main_member_name` and `main_member_email`: invite again with
  `POST /residents/{main_member_id}/send-invitation`. Invite a first resident with `POST /residents/` (role `resident`, `location_id`
  and `residency_start_date`).
- `POST /locations/` (201) and `PUT /locations/{location_id}` take the same fields without the label. A location needs a street name or
  a description; a house number needs a street name, a suffix needs a house number, zip code and city need a street name. Answers 409
  when the location already exists (compared without case).
- `DELETE /locations/{location_id}` (204) answers 409 while a household is connected to the location.

### Households Endpoints (manager)

- `GET /households/` lists every household, by location: `location_id`, `location`, `start_date`, `end_date`, `state` (`upcoming`, `active` or `ended`
  today), the `members` (main member first), `last_charged_at` (the last charge of any member that delivered energy) and `charging`
  (charged in the last 30 days).
- `GET /households/summary` returns `active_households`, `upcoming_households`, `ended_households`, `charging_households` (a charge in
  the last `activity_days` = 30 days) and `changes`: the residencies that `start` or `end` within `change_window_days` = 30 days before
  or after today, in date order.
- `PUT /households/{household_id}` changes the `location_id` and `start_date` / `end_date` (all optional, `null` clears a date).
  Answers 404 for an unknown location, 409 when the residency would overlap another household at the location, 400 when the end
  date is before the start date.
- `POST /households/{household_id}/members` invites a household member, `PUT /households/{household_id}/termination` sets the end date.

3. **Activate resident account with token**
   ```
   GET https://apt.aircokopen.nu/api/residents/activate/{token}
   GET https://apt.aircokopen.nu/api/residents/activate/abc123def456
   ```

### Cards Endpoints

4. **Get all cards** (with pagination)
   ```
   GET https://apt.aircokopen.nu/api/cards/
   GET https://apt.aircokopen.nu/api/cards/?skip=0&limit=100
   GET https://apt.aircokopen.nu/api/cards/?skip=20&limit=25
   ```

5. **Authenticate card by RFID**
   ```
   GET https://apt.aircokopen.nu/api/cards/authenticate/{rfid}?station_id={station_id}
   GET https://apt.aircokopen.nu/api/cards/authenticate/123456789?station_id=station_001
   GET https://apt.aircokopen.nu/api/cards/authenticate/ABC123DEF?station_id=charging_station_1
   ```
   *Note: This endpoint requires an API key in the Authorization header*

6. **Get refused cards** (failed authentications from last 5 minutes)
   ```
   GET https://apt.aircokopen.nu/api/cards/refused
   ```
   *Note: This endpoint requires authentication via cookie. Cards that are registered already are left out.*

7. **Switch a card off or on** (manager)
   ```
   PUT https://apt.aircokopen.nu/api/cards/{rfid}/enabled   { "enabled": false }
   ```
   A card that is off stays registered but cannot start a charge: the station refuses it and it is not remembered as a new
   card. Cards carry an `enabled` flag in every card response. Only managers can switch a card on again, not its owner.

## Example Usage with curl

```bash
# Get all residents
curl https://apt.aircokopen.nu/api/residents/

# Get specific resident
curl https://apt.aircokopen.nu/api/residents/1

# Get all cards
curl https://apt.aircokopen.nu/api/cards/

# Authenticate card (requires API key)
curl -H "Authorization: Bearer YOUR_API_KEY" \
     "https://apt.aircokopen.nu/api/cards/authenticate/123456789?station_id=station_001"

# Get refused cards (requires auth cookie)
curl -b "auth_token=YOUR_AUTH_TOKEN" \
     https://apt.aircokopen.nu/api/cards/refused

# Activate account
curl https://apt.aircokopen.nu/api/residents/activate/your_invitation_token
```

## Example Usage with JavaScript/fetch

```javascript
// Get all residents
fetch('https://apt.aircokopen.nu/api/residents/')
  .then(response => response.json())
  .then(data => console.log(data));

// Get specific resident
fetch('https://apt.aircokopen.nu/api/residents/1')
  .then(response => response.json())
  .then(data => console.log(data));

// Authenticate card
fetch('https://apt.aircokopen.nu/api/cards/authenticate/123456789?station_id=station_001', {
  headers: {
    'Authorization': 'Bearer YOUR_API_KEY'
  }
})
.then(response => response.json())
.then(data => console.log(data));

// Get refused cards (with cookie)
fetch('https://apt.aircokopen.nu/api/cards/refused', {
  credentials: 'include' // This sends cookies
})
.then(response => response.json())
.then(data => console.log(data));
```

## Response Formats

### Residents Response
```json
{
  "id": 1,
  "full_name": "John Doe",
  "email": "john@example.com",
  "status": "active",
  "roles": ["manager", "resident"],
  "location_id": 3,
  "location": {
    "id": 3,
    "street_name": "Hoofdstraat",
    "house_number": "12",
    "house_number_suffix": null,
    "zip_code": "3511 AB",
    "city": "Utrecht",
    "description": null,
    "label": "Hoofdstraat 12"
  },
  "household_head_id": null,
  "invite_expires_at": null
}
```

### Cards Response
```json
{
  "rfid": "123456789",
  "resident_id": 1
}
```

### Card Authentication Response
```json
{
  "resident_id": 1
}
```

### Refused Cards Response
```json
{
  "refused_cards": [
    {
      "id": 1,
      "rfid": "123456789",
      "station_id": "station_001",
      "timestamp": "2024-01-15T10:30:00Z"
    }
  ]
}
```

## Error Responses

### 404 - Not Found
```json
{
  "detail": "Resident not found"
}
```

### 401 - Unauthorized
```json
{
  "detail": "Unauthorized: Missing auth token"
}
```

### 400 - Bad Request
```json
{
  "detail": "Resident is already active"
}
```

## WebSocket Endpoint

For OCPP WebSocket connections:
```
wss://apt.aircokopen.nu/ws
```

## Notes

- All endpoints support CORS for cross-origin requests
- SSL/TLS encryption is enabled for all production endpoints
- API key authentication is required for card authentication endpoints
- Cookie-based authentication is required for refused cards endpoint
- Pagination is supported with `skip` and `limit` parameters 