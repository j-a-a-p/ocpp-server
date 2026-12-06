import { describe, expect, it } from "vitest";
import type { StrategyCostMonth } from "../services/analysisService";
import { cheapest, dayAheadDifference, totalsOf } from "./analysis";

const month = (values: Partial<StrategyCostMonth>): StrategyCostMonth => ({
  year: 2026,
  month: 11,
  month_name: "November",
  energy_kwh: 0,
  normaal_dal_cost: 0,
  day_ahead_cost: 0,
  billed_cost: 0,
  billed_strategy: null,
  day_ahead_coverage: 1,
  ...values,
});

describe("dayAheadDifference", () => {
  it("is day ahead minus normaal and dal", () => {
    expect(dayAheadDifference({ normaal_dal_cost: 30, day_ahead_cost: 25 })).toBe(-5);
    expect(dayAheadDifference({ normaal_dal_cost: 30, day_ahead_cost: 32 })).toBe(2);
  });
});

describe("cheapest", () => {
  it("names the strategy with the lower cost", () => {
    expect(cheapest({ normaal_dal_cost: 30, day_ahead_cost: 25 })).toBe("day_ahead_15min");
    expect(cheapest({ normaal_dal_cost: 25, day_ahead_cost: 30 })).toBe("normaal_dal");
  });

  it("calls costs within half a cent equal", () => {
    expect(cheapest({ normaal_dal_cost: 25, day_ahead_cost: 25.004 })).toBe("equal");
    expect(cheapest({ normaal_dal_cost: 25, day_ahead_cost: 25.01 })).toBe("normaal_dal");
  });
});

describe("totalsOf", () => {
  it("adds the months up", () => {
    const totals = totalsOf([
      month({ energy_kwh: 100, normaal_dal_cost: 30, day_ahead_cost: 25, billed_cost: 30 }),
      month({ energy_kwh: 50, normaal_dal_cost: 15, day_ahead_cost: 17.5, billed_cost: 17.5 }),
    ]);

    expect(totals).toMatchObject({ energy_kwh: 150, normaal_dal_cost: 45, day_ahead_cost: 42.5, billed_cost: 47.5 });
  });

  it("weighs the market price coverage by the energy of each month", () => {
    const totals = totalsOf([
      month({ energy_kwh: 100, day_ahead_coverage: 1 }),
      month({ energy_kwh: 50, day_ahead_coverage: 0.5 }),
    ]);

    expect(totals.day_ahead_coverage).toBeCloseTo(125 / 150);
  });

  it("is complete without energy", () => {
    expect(totalsOf([])).toEqual({ energy_kwh: 0, normaal_dal_cost: 0, day_ahead_cost: 0, billed_cost: 0, day_ahead_coverage: 1 });
  });
});
