import { API_BASE_URL } from '../config';

export interface Settings {
  /** What a liter of petrol costs, set by management. */
  petrol_price_eur_liter: number;
  updated_at: string;
}

export const getSettings = async (): Promise<Settings> => {
  const response = await fetch(`${API_BASE_URL}/settings/`, {
    credentials: 'include',
  });

  if (!response.ok) {
    throw new Error('Failed to fetch the settings');
  }

  return response.json();
};
