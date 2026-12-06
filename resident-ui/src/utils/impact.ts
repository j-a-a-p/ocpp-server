import type { ChargeTransaction } from "../services/chargeTransactionService";
import { parseUtc } from "./dates";

// 100% green electricity compared with the average EU petrol car.
export const CO2_KG_PER_KWH = 0.85;
// What an average mature tree absorbs in a year.
export const CO2_KG_PER_TREE_YEAR = 22.0;
// The tailpipe emissions of one liter of petrol.
export const CO2_KG_PER_LITER_PETROL = 2.31;

export interface GreenImpact {
  co2SavedKg: number;
  treeYears: number;
  petrolLiters: number;
  /** What the same energy would have cost in a petrol car. 0 without a petrol price. */
  petrolCostEur: number;
}

const round2 = (value: number): number => Number(value.toFixed(2));

/** The positive environmental impact of charging kWh with 100% green electricity, and what petrol would have cost instead. */
export const calculateGreenImpact = (kWh: number, petrolPriceEurLiter = 0): GreenImpact => {
  if (!kWh || kWh <= 0) {
    return { co2SavedKg: 0, treeYears: 0, petrolLiters: 0, petrolCostEur: 0 };
  }

  const co2SavedKg = kWh * CO2_KG_PER_KWH;
  const treeYears = co2SavedKg / CO2_KG_PER_TREE_YEAR;
  const petrolLiters = co2SavedKg / CO2_KG_PER_LITER_PETROL;

  return {
    co2SavedKg: round2(co2SavedKg),
    treeYears: round2(treeYears),
    petrolLiters: round2(petrolLiters),
    // Calculated from the unrounded liters, so the rounding of the liters does not end up in the cost.
    petrolCostEur: round2(petrolLiters * Math.max(0, petrolPriceEurLiter)),
  };
};

export const MONTH_LABELS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

export interface MonthlyEnergyPoint {
  month: string;
  /** A string, so the chart takes it as a category and not as a number. */
  year: string;
  energy: number;
}

/**
 * The energy per month for the latest years that have charges, for a year-to-year comparison. Every year gets all
 * twelve months (zero where nothing was charged) so the same month of each year is next to each other.
 * Oldest year first. At most `maxYears` years.
 */
export const monthlyEnergyPerYear = (transactions: ChargeTransaction[], maxYears = 3): MonthlyEnergyPoint[] => {
  const perYear = new Map<number, number[]>();

  transactions.forEach((transaction) => {
    if (!transaction.final_energy_kwh) return;
    const date = parseUtc(transaction.created);
    const months = perYear.get(date.getFullYear()) ?? new Array<number>(12).fill(0);
    months[date.getMonth()] += transaction.final_energy_kwh;
    perYear.set(date.getFullYear(), months);
  });

  const years = [...perYear.keys()].sort((a, b) => b - a).slice(0, maxYears).reverse();

  return years.flatMap((year) =>
    perYear.get(year)!.map((energy, index) => ({ month: MONTH_LABELS[index], year: String(year), energy: Number(energy.toFixed(2)) }))
  );
};
