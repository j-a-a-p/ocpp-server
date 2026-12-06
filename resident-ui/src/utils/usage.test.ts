import { describe, expect, it } from "vitest";
import type { UsageMonth } from "../services/analysisService";
import { monthLabel, myCostWith, personalUsagePoints, totalUsagePoints, usageTotals } from "./usage";

const month = (values: Partial<UsageMonth>): UsageMonth => ({
  year: 2026,
  month: 11,
  month_name: "November",
  total_kwh: 0,
  my_kwh: 0,
  my_cost: 0,
  my_normaal_dal_cost: 0,
  my_day_ahead_cost: 0,
  ...values,
});

describe("monthLabel", () => {
  it("is the short month name and the year", () => {
    expect(monthLabel({ year: 2026, month: 1 })).toBe("Jan 2026");
    expect(monthLabel({ year: 2025, month: 12 })).toBe("Dec 2025");
  });
});

describe("usageTotals", () => {
  it("adds the months up and gives your share of the total", () => {
    const totals = usageTotals([
      month({ total_kwh: 100, my_kwh: 20, my_cost: 6 }),
      month({ total_kwh: 50, my_kwh: 5, my_cost: 1.5 }),
    ]);

    expect(totals).toMatchObject({ totalKwh: 150, myKwh: 25, myCost: 7.5 });
    expect(totals.myShare).toBeCloseTo(25 / 150);
  });

  it("has a share of zero when nothing was charged", () => {
    expect(usageTotals([])).toEqual({ totalKwh: 0, myKwh: 0, myCost: 0, myShare: 0 });
  });
});

describe("totalUsagePoints", () => {
  it("splits each month in your part and the part of the others", () => {
    expect(totalUsagePoints([month({ year: 2026, month: 10, total_kwh: 100, my_kwh: 20 })])).toEqual([
      { month: "Oct 2026", who: "You", energy: 20 },
      { month: "Oct 2026", who: "Others", energy: 80 },
    ]);
  });

  it("never gives the others a negative part", () => {
    expect(totalUsagePoints([month({ total_kwh: 9.999, my_kwh: 10 })])[1].energy).toBe(0);
  });
});

describe("personalUsagePoints", () => {
  it("gives your energy and cost per month", () => {
    expect(personalUsagePoints([month({ month: 10, my_kwh: 20, my_cost: 6 })])).toEqual([{ month: "Oct 2026", energy: 20, cost: 6 }]);
  });
});

describe("myCostWith", () => {
  it("adds up what your charges would have cost with the given strategy", () => {
    const months = [month({ my_normaal_dal_cost: 3, my_day_ahead_cost: 2 }), month({ my_normaal_dal_cost: 1.5, my_day_ahead_cost: 3 })];

    expect(myCostWith(months, "normaal_dal")).toBe(4.5);
    expect(myCostWith(months, "day_ahead_15min")).toBe(5);
  });
});