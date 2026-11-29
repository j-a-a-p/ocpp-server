import { API_BASE_URL } from '../config';

export type TariffType = 'normaal' | 'dal';

/**
 * A normaal or dal price per kWh. Every price type is split the same way: the total including energy tax and
 * VAT, the two taxes in it, and the net price excluding both (calculated by the API).
 */
export interface Price {
  id: number;
  price_type: TariffType;
  total_price_eur_kwh: number;
  energy_tax_eur_kwh: number;
  vat_percent: number;
  /** Calculated: the VAT in the total price. */
  vat_eur_kwh: number;
  /** Calculated: the price excluding energy tax and VAT. */
  net_price_eur_kwh: number;
  end_date: string | null;
  created: string;
}

export interface ChargingCostCreate {
  /** Normaal price per kWh, including energy tax and VAT. */
  kwh_price: number;
  /** Dal price per kWh, including energy tax and VAT. */
  kwh_price_dal?: number;
  start_date: string;
  /** The energy tax in both prices, per kWh excluding VAT. */
  energy_tax_eur_kwh?: number;
  vat_percent?: number;
}

export interface ActiveChargingCost {
  id: number;
  kwh_price: number;
  kwh_price_dal: number | null;
  end_date: string | null;
  created: string;
  current_tariff: TariffType;
  current_kwh_price: number;
  normaal: Price;
  dal: Price;
}

export const chargingCostService = {
  async getAllChargingCosts(): Promise<Price[]> {
    const response = await fetch(`${API_BASE_URL}/charging-costs/`, {
      credentials: 'include',
    });
    
    if (!response.ok) {
      throw new Error('Failed to fetch charging costs');
    }
    
    return response.json();
  },

  async getActiveChargingCost(): Promise<ActiveChargingCost> {
    const response = await fetch(`${API_BASE_URL}/charging-costs/active`, {
      credentials: 'include',
    });
    
    if (!response.ok) {
      throw new Error('Failed to fetch active charging cost');
    }
    
    return response.json();
  },

  /** Creates a normaal and a dal price; returns both. */
  async createChargingCost(cost: ChargingCostCreate): Promise<Price[]> {
    const response = await fetch(`${API_BASE_URL}/charging-costs/`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      credentials: 'include',
      body: JSON.stringify(cost),
    });
    
    if (!response.ok) {
      const errorData = await response.json().catch(() => ({}));
      throw new Error(errorData.detail || 'Failed to create charging cost');
    }
    
    return response.json();
  },
};
