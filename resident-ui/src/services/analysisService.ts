import { API_BASE_URL } from '../config';

export type PriceStrategy = 'normaal_dal' | 'day_ahead_15min';

/** One month of charged energy. */
export interface UsageMonth {
  year: number;
  /** 1 is January, Dutch time. */
  month: number;
  month_name: string;
  /** All charges at the chargers, of every resident together. */
  total_kwh: number;
  /** The charges with your own cards. */
  my_kwh: number;
  /** What your own charges cost, as billed. */
  my_cost: number;
  /** What your own charges would have cost with normaal and dal prices. */
  my_normaal_dal_cost: number;
  /** What your own charges would have cost with day ahead prices. */
  my_day_ahead_cost: number;
}

export interface Usage {
  /** The strategy charges are billed with today. */
  current_strategy: PriceStrategy;
  /** The past twelve months from the first charge until this month, oldest first. */
  months: UsageMonth[];
}

export const getUsage = async (): Promise<Usage> => {
  const response = await fetch(`${API_BASE_URL}/analysis/usage`, {
    credentials: 'include',
  });

  if (!response.ok) {
    throw new Error('Failed to fetch the usage');
  }

  return response.json();
};
