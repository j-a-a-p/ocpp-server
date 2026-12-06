import { API_BASE_URL } from '../config';
import type { EnergyPriceType } from './energyPriceService';

/** The strategy that was billed in a month: one of the two, or "mixed" when it was switched during the month. */
export type BilledStrategy = EnergyPriceType | 'mixed';

/** One month of charged energy, priced by each pricing strategy. All costs include energy tax and VAT. */
export interface StrategyCostMonth {
  year: number;
  /** 1 is January, Dutch time. */
  month: number;
  month_name: string;
  energy_kwh: number;
  /** What the energy costs with the normaal and dal tariffs. */
  normaal_dal_cost: number;
  /** What it costs with the day-ahead market price plus markup, energy tax and VAT. */
  day_ahead_cost: number;
  /** What the charge reports show: each day by the strategy that was in force then. */
  billed_cost: number;
  billed_strategy: BilledStrategy | null;
  /** 0 to 1: the share of the energy with a stored market price. The rest is priced with the tariff. */
  day_ahead_coverage: number;
}

export interface StrategyCosts {
  /** The strategy in force today. */
  current_strategy: EnergyPriceType;
  /** YYYY-MM-DD, the day of the first charge. */
  charges_from: string | null;
  /** YYYY-MM-DD, the first and the last day with a stored market price. */
  day_ahead_prices_from: string | null;
  day_ahead_prices_until: string | null;
  /** Oldest first. */
  months: StrategyCostMonth[];
}

export const getStrategyCosts = async (): Promise<StrategyCosts> => {
  const response = await fetch(`${API_BASE_URL}/analysis/strategy-costs`, {
    credentials: 'include',
  });

  if (!response.ok) {
    throw new Error('Failed to fetch the analysis');
  }

  return response.json();
};
