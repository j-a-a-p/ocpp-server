import { API_BASE_URL } from '../config';

/** The general settings. */
export interface Settings {
  /** What a liter of petrol costs. The resident portal compares the charging costs with it. */
  petrol_price_eur_liter: number;
  updated_at: string;
}

export type SettingsUpdate = Omit<Settings, 'updated_at'>;

export const getSettings = async (): Promise<Settings> => {
  const response = await fetch(`${API_BASE_URL}/settings/`, {
    credentials: 'include',
  });

  if (!response.ok) {
    throw new Error('Failed to fetch the settings');
  }

  return response.json();
};

export const updateSettings = async (settings: SettingsUpdate): Promise<Settings> => {
  const response = await fetch(`${API_BASE_URL}/settings/`, {
    method: 'PUT',
    headers: {
      'Content-Type': 'application/json',
    },
    credentials: 'include',
    body: JSON.stringify(settings),
  });

  if (!response.ok) {
    const errorData = await response.json().catch(() => ({}));
    throw new Error(typeof errorData.detail === 'string' ? errorData.detail : 'Failed to save the settings');
  }

  return response.json();
};
