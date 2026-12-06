import { API_BASE_URL } from '../config';
import type { EnergyPriceType } from './energyPriceService';

/** A pricing strategy that management can switch on or off. */
export interface PricingStrategy {
  code: EnergyPriceType;
  /** Whether the strategy can be used. */
  enabled: boolean;
  /** The strategy used for charging now. It cannot be switched off. */
  in_use: boolean;
  updated_at: string;
}

export const getPricingStrategies = async (): Promise<PricingStrategy[]> => {
  const response = await fetch(`${API_BASE_URL}/pricing-strategies/`, {
    credentials: 'include',
  });

  if (!response.ok) {
    throw new Error('Failed to fetch the pricing strategies');
  }

  return response.json();
};

export const setPricingStrategyEnabled = async (code: EnergyPriceType, enabled: boolean): Promise<PricingStrategy> => {
  const response = await fetch(`${API_BASE_URL}/pricing-strategies/${code}`, {
    method: 'PUT',
    headers: {
      'Content-Type': 'application/json',
    },
    credentials: 'include',
    body: JSON.stringify({ enabled }),
  });

  if (!response.ok) {
    const errorData = await response.json().catch(() => ({}));
    throw new Error(typeof errorData.detail === 'string' ? errorData.detail : 'Failed to save the pricing strategy');
  }

  return response.json();
};
