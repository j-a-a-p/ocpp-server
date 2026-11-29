import { describe, expect, it } from "vitest";
import type { ChargeTransaction } from "../services/chargeTransactionService";
import { locationKey, type LocationInfo } from "./location";
import { buildYearlyReport } from "./yearlyReport";

const place = (id: number, street_name: string, house_number: string, label: string): LocationInfo => ({
  id, street_name, house_number, house_number_suffix: null, zip_code: "3511 AB", city: "Utrecht", description: null, label,
});
const HOOFDSTRAAT = place(1, "Hoofdstraat", "12", "Hoofdstraat 12");
const KERKSTRAAT = place(2, "Kerkstraat", "3", "Kerkstraat 3");

const charge = (
  id: number,
  resident_name: string,
  created: string,
  final_energy_kwh: number,
  costs: number[],
  extra: Partial<ChargeTransaction> = {}
): ChargeTransaction => ({
  id, station_id: "CP1", rfid: "04AABBCC", created, final_energy_kwh, resident_name,
  location_id: HOOFDSTRAAT.id, location: HOOFDSTRAAT,
  total_cost: costs.reduce((sum, cost) => sum + cost, 0),
  ...extra,
});

// Mid-month dates, so the month is the same in every timezone.
const transactions = [
  charge(1, "Anna Anderson", "2026-11-20T12:00:00", 5.5, [1, 0.65], { card_name: "Tesla", ended: "2026-11-20T13:30:00" }),
  charge(2, "Anna Anderson", "2026-11-05T12:00:00", 10, [3]),
  charge(3, "Bob Brown", "2026-11-12T12:00:00", 8, [2.4]), // lives at the same location as Anna
  charge(7, "Carol Clark", "2026-11-13T12:00:00", 9, [2.7], { location_id: KERKSTRAAT.id, location: KERKSTRAAT }),
  charge(4, "Anna Anderson", "2026-10-15T12:00:00", 4, [1.2]),
  charge(5, "Anna Anderson", "2025-12-15T12:00:00", 6, [1.8]),
  charge(6, "Anna Anderson", "2026-11-14T12:00:00", 0, []), // failed start: no energy
];

describe("buildYearlyReport", () => {
  const home = locationKey({ location_id: HOOFDSTRAAT.id });
  const report = buildYearlyReport(transactions, home, 2026, new Date("2026-12-31T10:00:00Z"));

  it("adds up what the location has to pay and the energy of that year", () => {
    expect(report.location).toBe("Hoofdstraat 12");
    expect(report.location_key).toBe(home);
    expect(report.year).toBe(2026);
    expect(report.total_cost).toBeCloseTo(8.25);
    expect(report.total_energy).toBeCloseTo(27.5);
    expect(report.generated).toEqual(new Date("2026-12-31T10:00:00Z"));
  });

  it("names everybody who charged at the location, in order of name", () => {
    expect(report.residents).toEqual(["Anna Anderson", "Bob Brown"]);
  });

  it("lists the charges of everybody at the location oldest first, without other locations, other years and failed charges", () => {
    expect(report.sessions.map((session) => session.id)).toEqual([4, 2, 3, 1]);
    expect(report.sessions.map((session) => session.resident)).toEqual(["Anna Anderson", "Anna Anderson", "Bob Brown", "Anna Anderson"]);
  });

  it("takes the name of the card, or the card number without a name, and the end of the charge", () => {
    const [october, , , november] = report.sessions;

    expect(november).toMatchObject({ card: "Tesla", station: "CP1", energy: 5.5 });
    expect(november.cost).toBeCloseTo(1.65);
    expect(november.ended).toEqual(new Date("2026-11-20T13:30:00Z"));
    expect(october.card).toBe("04AABBCC");
    expect(october.ended).toBeNull();
  });

  it("groups the charges per month, January first", () => {
    expect(report.months.map(({ month, name, sessions }) => [month, name, sessions])).toEqual([
      [10, "October", 1],
      [11, "November", 3],
    ]);
    expect(report.months[1].energy).toBeCloseTo(23.5);
    expect(report.months[1].cost).toBeCloseTo(7.05);
  });

  it("is empty for a location or year without charges", () => {
    const empty = buildYearlyReport(transactions, "nobody", 2026);

    expect(empty.sessions).toEqual([]);
    expect(empty.months).toEqual([]);
    expect(empty.residents).toEqual([]);
    expect(empty.total_cost).toBe(0);
  });

  it("reports the charges of residents without a location together", () => {
    const nowhere = { location_id: null, location: null };
    const loose = [
      charge(1, "Dave Dee", "2026-11-05T12:00:00", 3, [1], nowhere),
      charge(2, "Eve Ewing", "2026-11-06T12:00:00", 2, [0.6], nowhere),
    ];

    const result = buildYearlyReport(loose, locationKey({}), 2026);

    expect(result.location).toBe("No location");
    expect(result.sessions).toHaveLength(2);
  });

  it("splits consecutive households at the same location and clips the period to their stay", () => {
    const split = [
      charge(1, "Anna Anderson", "2026-03-05T12:00:00", 10, [3], {
        household_id: 10, main_resident_name: "Anna Anderson", main_resident_email: "anna@example.com",
        residency_start_date: "2025-05-01", residency_end_date: "2026-06-30",
      }),
      charge(2, "Carol Clark", "2026-08-05T12:00:00", 8, [2.4], {
        household_id: 20, main_resident_name: "Carol Clark", main_resident_email: "carol@example.com",
        residency_start_date: "2026-07-01", residency_end_date: null,
      }),
    ];

    const first = buildYearlyReport(split, "household:10", 2026);
    const second = buildYearlyReport(split, "household:20", 2026);

    expect(first).toMatchObject({
      main_resident: "Anna Anderson",
      main_resident_email: "anna@example.com",
      period_start: "2026-01-01",
      period_end: "2026-06-30",
      total_energy: 10,
    });
    expect(second).toMatchObject({
      main_resident: "Carol Clark",
      period_start: "2026-07-01",
      period_end: "2026-12-31",
      total_energy: 8,
    });
  });
});
