import dayjs from "dayjs";
import type { PriceStrategy, UsageMonth } from "../services/analysisService";

export const monthLabel = (month: Pick<UsageMonth, "year" | "month">): string =>
  dayjs(new Date(month.year, month.month - 1, 1)).format("MMM YYYY");

export interface UsageTotals {
  totalKwh: number;
  myKwh: number;
  myCost: number;
  /** Your part of all the energy, 0 to 1; 0 when nothing was charged. */
  myShare: number;
}

export const usageTotals = (months: UsageMonth[]): UsageTotals => {
  const totalKwh = months.reduce((sum, month) => sum + month.total_kwh, 0);
  const myKwh = months.reduce((sum, month) => sum + month.my_kwh, 0);
  const myCost = months.reduce((sum, month) => sum + month.my_cost, 0);
  return { totalKwh, myKwh, myCost, myShare: totalKwh > 0 ? myKwh / totalKwh : 0 };
};

export const OTHER_STRATEGY: Record<PriceStrategy, PriceStrategy> = { normaal_dal: "day_ahead_15min", day_ahead_15min: "normaal_dal" };

export const STRATEGY_TITLES: Record<PriceStrategy, string> = { normaal_dal: "Normaal and dal", day_ahead_15min: "Day ahead 15 min" };

/** What your own charges of these months would have cost with the given strategy. */
export const myCostWith = (months: UsageMonth[], strategy: PriceStrategy): number =>
  months.reduce((sum, month) => sum + (strategy === "normaal_dal" ? month.my_normaal_dal_cost : month.my_day_ahead_cost), 0);

export interface TotalUsagePoint {
  month: string;
  who: "You" | "Others";
  energy: number;
}

/** The total energy per month as two stacked parts: your own charges and everybody else's. */
export const totalUsagePoints = (months: UsageMonth[]): TotalUsagePoint[] =>
  months.flatMap((month) => [
    { month: monthLabel(month), who: "You" as const, energy: month.my_kwh },
    // The meter can round: the others are never negative.
    { month: monthLabel(month), who: "Others" as const, energy: Math.max(0, month.total_kwh - month.my_kwh) },
  ]);

export interface PersonalUsagePoint {
  month: string;
  energy: number;
  cost: number;
}

export const personalUsagePoints = (months: UsageMonth[]): PersonalUsagePoint[] =>
  months.map((month) => ({ month: monthLabel(month), energy: month.my_kwh, cost: month.my_cost }));
