import { API_BASE_URL } from '../config';

export interface ChargingProfilePeriod {
  start_minute: number;
  limit_kw: number;
}

/** A charging profile as provided with the system. Profiles are only read, never changed. */
export interface ChargingProfile {
  id: number;
  name: string;
  profile_type: string;
  status: string;
  is_default: boolean;
  /** What the profile does, for example "11 kW, no charging between 16:00 and 22:00". */
  summary: string;
  /** Why residents cannot choose the profile now, null when they can. */
  unavailable_reason: string | null;
  periods: ChargingProfilePeriod[];
}

export const chargingProfileService = {
  async getProfiles(): Promise<ChargingProfile[]> {
    const response = await fetch(`${API_BASE_URL}/charging-profiles/`, {
      credentials: 'include',
    });
    if (!response.ok) {
      throw new Error('Failed to fetch charging profiles');
    }
    return response.json();
  },
};
