import type { StrategyCostMonth } from "../services/analysisService";

/** Below half a cent, two costs are the same to the customer. */
const EQUAL_WITHIN_EUR = 0.005;

export type Cheapest = "normaal_dal" | "day_ahead_15min" | "equal";

export interface CostTotals {
  energy_kwh: number;
  normaal_dal_cost: number;
  day_ahead_cost: number;
  billed_cost: number;
  /** The share of all energy with a stored market price, 1 without energy. */
  day_ahead_coverage: number;
}

/** Day ahead minus normaal and dal: negative when day ahead is cheaper. */
export const dayAheadDifference = (month: Pick<StrategyCostMonth, "normaal_dal_cost" | "day_ahead_cost">): number =>
  month.day_ahead_cost - month.normaal_dal_cost;

export const cheapest = (month: Pick<StrategyCostMonth, "normaal_dal_cost" | "day_ahead_cost">): Cheapest => {
  const difference = dayAheadDifference(month);
  if (Math.abs(difference) < EQUAL_WITHIN_EUR) return "equal";
  return difference < 0 ? "day_ahead_15min" : "normaal_dal";
};

export const totalsOf = (months: StrategyCostMonth[]): CostTotals => {
  const totals = months.reduce(
    (sum, month) => ({
      energy_kwh: sum.energy_kwh + month.energy_kwh,
      normaal_dal_cost: sum.normaal_dal_cost + month.normaal_dal_cost,
      day_ahead_cost: sum.day_ahead_cost + month.day_ahead_cost,
      billed_cost: sum.billed_cost + month.billed_cost,
      withMarketPrice: sum.withMarketPrice + month.energy_kwh * month.day_ahead_coverage,
    }),
    { energy_kwh: 0, normaal_dal_cost: 0, day_ahead_cost: 0, billed_cost: 0, withMarketPrice: 0 },
  );
  const { withMarketPrice, ...rest } = totals;
  return { ...rest, day_ahead_coverage: totals.energy_kwh > 0 ? withMarketPrice / totals.energy_kwh : 1 };
};
