import { API_BASE_URL } from '../config';

/** The general settings. */
export interface Settings {
  /** What a liter of petrol costs. The resident portal compares the charging costs with it. */
  petrol_price_eur_liter: number;
  /** Where the chargers are, null until it is set. The sunshine charging profile needs it. */
  latitude: number | null;
  longitude: number | null;
  updated_at: string;
}

/** Only the settings that are sent are changed. The location is both numbers or both null. */
export type SettingsUpdate = Partial<Omit<Settings, 'updated_at'>>;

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
