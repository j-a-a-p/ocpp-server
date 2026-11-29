import { API_BASE_URL } from '../config';
import type { EnergyPriceType } from './energyPriceService';

/** One period of 15 minutes. starts_at is UTC without timezone, like every timestamp of the API. */
export interface DayAheadPeriod {
  starts_at: string;
  /** The day-ahead market price as published. */
  market_price_eur_mwh: number;
  /** Calculated: the market price plus the supplier margin, excluding energy tax and VAT. */
  net_price_eur_kwh: number;
  energy_tax_eur_kwh: number;
  vat_percent: number;
  /** Calculated: the VAT in the total price. */
  vat_eur_kwh: number;
  /** What the kWh really costs: net price, energy tax and VAT. */
  total_price_eur_kwh: number;
  /** Day ahead 15 min only, within the window up to the deadline. */
  planned_power_kw: number | null;
  planned_energy_kwh: number | null;
}

export interface DayAheadPrices {
  price_type: EnergyPriceType;
  window_start: string;
  window_end: string;
  deadline: string | null;
  /** The end of the last stored period. Before the window end, tomorrow's prices are not published yet. */
  prices_until: string | null;
  target_kwh: number;
  planned_kwh: number | null;
  /** null while the prices do not reach the deadline yet. */
  feasible: boolean | null;
  max_power_kw: number | null;
  periods: DayAheadPeriod[];
}

export const getNext24HourPrices = async (): Promise<DayAheadPrices> => {
  const response = await fetch(`${API_BASE_URL}/day-ahead-prices/next-24h`, {
    credentials: 'include',
  });

  if (!response.ok) {
    throw new Error('Failed to fetch the day-ahead prices');
  }

  return response.json();
};
