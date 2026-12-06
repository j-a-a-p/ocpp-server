import { API_BASE_URL } from '../config';
import type { EnergyPriceType } from './energyPriceService';

/** A pricing strategy that management can switch on or off. */
export interface PricingStrategy {
  code: EnergyPriceType;
  /** Whether the strategy can be used. */
  enabled: boolean;
  /** The strategy in force today. It cannot be switched off. */
  in_use: boolean;
  /** The day (YYYY-MM-DD) a scheduled switch to this strategy starts. Such a strategy cannot be switched off either. */
  scheduled_from: string | null;
  updated_at: string;
}

export type SwitchStatus = 'past' | 'current' | 'scheduled';

/** A switch to a strategy from a day on (local date, Dutch time). */
export interface StrategySwitch {
  id: number;
  strategy: EnergyPriceType;
  /** YYYY-MM-DD. The strategy applies from the start of this day. */
  start_date: string;
  status: SwitchStatus;
  created: string;
}

const failure = async (response: Response, fallback: string): Promise<Error> => {
  const errorData = await response.json().catch(() => ({}));
  return new Error(typeof errorData.detail === 'string' ? errorData.detail : fallback);
};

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
    throw await failure(response, 'Failed to save the pricing strategy');
  }

  return response.json();
};

/** The switches between strategies, the latest start day first. */
export const getStrategySchedule = async (): Promise<StrategySwitch[]> => {
  const response = await fetch(`${API_BASE_URL}/pricing-strategies/schedule`, {
    credentials: 'include',
  });

  if (!response.ok) {
    throw new Error('Failed to fetch the strategy schedule');
  }

  return response.json();
};

export const scheduleStrategySwitch = async (strategy: EnergyPriceType, startDate: string): Promise<StrategySwitch> => {
  const response = await fetch(`${API_BASE_URL}/pricing-strategies/schedule`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    credentials: 'include',
    body: JSON.stringify({ strategy, start_date: startDate }),
  });

  if (!response.ok) {
    throw await failure(response, 'Failed to schedule the switch');
  }

  return response.json();
};

export const cancelStrategySwitch = async (id: number): Promise<void> => {
  const response = await fetch(`${API_BASE_URL}/pricing-strategies/schedule/${id}`, {
    method: 'DELETE',
    credentials: 'include',
  });

  if (!response.ok) {
    throw await failure(response, 'Failed to cancel the switch');
  }
};
