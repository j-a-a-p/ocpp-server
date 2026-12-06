import { API_BASE_URL } from '../config';

/** A phone or computer that is signed in to the account. */
export interface AuthSession {
  id: number;
  device_name: string;
  created: string;
  last_used_at: string;
  is_current: boolean;
}

export const getSessions = async (): Promise<AuthSession[]> => {
  const response = await fetch(`${API_BASE_URL}/auth/sessions`, {
    credentials: 'include',
  });

  if (!response.ok) {
    throw new Error('Failed to load your devices');
  }

  return response.json();
};

export const revokeSession = async (id: number): Promise<void> => {
  const response = await fetch(`${API_BASE_URL}/auth/sessions/${id}`, {
    method: 'DELETE',
    credentials: 'include',
  });

  if (!response.ok) {
    const errorData = await response.json().catch(() => ({}));
    throw new Error(typeof errorData.detail === 'string' ? errorData.detail : 'Failed to sign out that device');
  }
};
