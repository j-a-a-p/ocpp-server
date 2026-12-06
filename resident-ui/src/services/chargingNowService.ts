import { API_BASE_URL } from '../config';

export type PriceStrategy = 'normaal_dal' | 'day_ahead_15min';
export type TariffName = 'normaal' | 'dal';

/** Whether the signed-in resident is charging, and the price per kWh of the strategy in force. */
export interface ChargingNow {
  charging: boolean;
  price_type: PriceStrategy;
  /** Null when the day-ahead price of the current 15 minutes is not known yet. */
  rate_eur_kwh: number | null;
  /** Which tariff applies now, for the normaal and dal strategy. */
  tariff: TariffName | null;
}

export const getChargingNow = async (): Promise<ChargingNow> => {
  const response = await fetch(`${API_BASE_URL}/charging-now`, {
    credentials: 'include',
  });

  if (!response.ok) {
    throw new Error('Failed to fetch the charging status');
  }

  return response.json();
};
