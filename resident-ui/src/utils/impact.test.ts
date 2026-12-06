import { describe, expect, it } from "vitest";
import type { ChargeTransaction } from "../services/chargeTransactionService";
import { calculateGreenImpact, monthlyEnergyPerYear } from "./impact";

const charge = (created: string, final_energy_kwh: number | null): ChargeTransaction => ({
  id: 1, station_id: "CP1", rfid: "04AABBCC", created, final_energy_kwh, power_logs: [],
});

describe("calculateGreenImpact", () => {
  it("calculates the impact of a 50 kWh charge", () => {
    expect(calculateGreenImpact(50)).toMatchObject({ co2SavedKg: 42.5, treeYears: 1.93, petrolLiters: 18.4 });
  });

  it("is zero without energy", () => {
    const none = { co2SavedKg: 0, treeYears: 0, petrolLiters: 0, petrolCostEur: 0 };
    expect(calculateGreenImpact(0, 2)).toEqual(none);
    expect(calculateGreenImpact(-5, 2)).toEqual(none);
    expect(calculateGreenImpact(Number.NaN, 2)).toEqual(none);
  });

  it("prices the petrol that the same energy would have burned", () => {
    // 50 kWh: 42.5 kg CO2 is 18.398 liters, at 2 euro per liter 36.80 euro.
    expect(calculateGreenImpact(50, 2).petrolCostEur).toBe(36.8);
  });

  it("has no petrol cost without a petrol price", () => {
    expect(calculateGreenImpact(50).petrolCostEur).toBe(0);
  });
});

describe("monthlyEnergyPerYear", () => {
  it("is empty without charges", () => {
    expect(monthlyEnergyPerYear([])).toEqual([]);
  });

  it("gives every year twelve months with the energy of that month", () => {
    const data = monthlyEnergyPerYear([charge("2026-03-15T12:00:00", 10), charge("2026-03-20T12:00:00", 5.5), charge("2026-06-15T12:00:00", 4)]);

    expect(data).toHaveLength(12);
    expect(data.find((point) => point.month === "Mar")).toEqual({ month: "Mar", year: "2026", energy: 15.5 });
    expect(data.find((point) => point.month === "Jun")?.energy).toBe(4);
    expect(data.find((point) => point.month === "Jan")?.energy).toBe(0);
  });

  it("limits to the latest three years, oldest first", () => {
    const data = monthlyEnergyPerYear([
      charge("2023-05-15T12:00:00", 1),
      charge("2024-05-15T12:00:00", 2),
      charge("2025-05-15T12:00:00", 3),
      charge("2026-05-15T12:00:00", 4),
    ]);

    expect([...new Set(data.map((point) => point.year))]).toEqual(["2024", "2025", "2026"]);
    expect(data).toHaveLength(36);
  });

  it("skips charges without energy", () => {
    expect(monthlyEnergyPerYear([charge("2026-05-15T12:00:00", null), charge("2026-05-16T12:00:00", 0)])).toEqual([]);
  });
});
