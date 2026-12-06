import { API_BASE_URL } from '../config';

/** The price used for charging: the normaal and dal tariffs, or the day-ahead price per 15 minutes. */
export type EnergyPriceType = 'normaal_dal' | 'day_ahead_15min';

/** The energy price settings. price_type is the strategy in use today, read only. The markup and the energy tax are in EUR/kWh and exclude VAT. */
export interface EnergyPrice {
  price_type: EnergyPriceType;
  /** Energy that must be ready by the deadline (day ahead 15 min). */
  energy_target_kwh: number;
  /** Local time, HH:MM. */
  deadline_time: string;
  /** Supplier margin per kWh, added to the market price. */
  markup_eur_kwh: number;
  /** Energy tax (energiebelasting) per kWh. */
  energy_tax_eur_kwh: number;
  vat_percent: number;
  updated_at: string;
  /** Read only: the lowest maximum power the charging stations reported, null while none has reported. */
  max_power_kw: number | null;
}

/** The strategy is not saved here: it is decided per day, see the pricing strategies. */
export type EnergyPriceUpdate = Omit<EnergyPrice, 'price_type' | 'updated_at' | 'max_power_kw'>;

export const getEnergyPrice = async (): Promise<EnergyPrice> => {
  const response = await fetch(`${API_BASE_URL}/energy-price`, {
    credentials: 'include',
  });

  if (!response.ok) {
    throw new Error('Failed to fetch the energy price');
  }

  return response.json();
};

export const updateEnergyPrice = async (settings: EnergyPriceUpdate): Promise<EnergyPrice> => {
  const response = await fetch(`${API_BASE_URL}/energy-price`, {
    method: 'PUT',
    headers: {
      'Content-Type': 'application/json',
    },
    credentials: 'include',
    body: JSON.stringify(settings),
  });

  if (!response.ok) {
    const errorData = await response.json().catch(() => ({}));
    throw new Error(typeof errorData.detail === 'string' ? errorData.detail : 'Failed to save the energy price');
  }

  return response.json();
};
