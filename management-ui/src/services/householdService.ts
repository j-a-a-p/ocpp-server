import { API_BASE_URL } from '../config';
import type { LocationInfo } from '../utils/location';

export type ResidencyState = 'upcoming' | 'active' | 'ended';

export interface HouseholdMember {
  id: number;
  full_name: string;
  email: string;
  status: string;
  is_main_member: boolean;
}

export interface Household {
  id: number;
  location_id: number;
  location: LocationInfo;
  /** YYYY-MM-DD. The residency is on from this day. */
  start_date: string | null;
  /** YYYY-MM-DD. The last day of the residency. */
  end_date: string | null;
  /** Today: upcoming, active or ended. */
  state: ResidencyState;
  /** The main member first. */
  members: HouseholdMember[];
  /** UTC. The last charge of any member that delivered energy. */
  last_charged_at: string | null;
  /** Charged in the last 30 days. */
  charging: boolean;
}

export interface HouseholdChange {
  household_id: number;
  /** The label of the location. */
  location: string;
  change: 'starts' | 'ends';
  /** YYYY-MM-DD */
  date: string;
  main_member_name: string | null;
  member_count: number;
}

export interface HouseholdSummary {
  /** The residency is on today. */
  active_households: number;
  /** Starts after today. */
  upcoming_households: number;
  ended_households: number;
  /** Charged in the last activity_days days. */
  charging_households: number;
  activity_days: number;
  change_window_days: number;
  /** Starts and ends within change_window_days of today, in date order. */
  changes: HouseholdChange[];
}

export interface HouseholdUpdate {
  location_id: number;
  start_date: string | null;
  end_date: string | null;
}

/** The main member of a new household, with the location and the day the residency starts. */
export interface NewHousehold extends Omit<HouseholdUpdate, 'start_date' | 'end_date'> {
  full_name: string;
  email: string;
  start_date: string;
}

export interface NewHouseholdMember {
  full_name: string;
  email: string;
}

/** The reason the server gives for a refusal, or the fallback. */
const failure = async (response: Response, fallback: string): Promise<Error> => {
  const errorData = await response.json().catch(() => ({}));
  return new Error(typeof errorData.detail === 'string' ? errorData.detail : fallback);
};

const send = (method: string, path: string, body: unknown) =>
  fetch(`${API_BASE_URL}${path}`, {
    method,
    headers: { 'Content-Type': 'application/json' },
    credentials: 'include',
    body: JSON.stringify(body),
  });

export const getHouseholds = async (): Promise<Household[]> => {
  const response = await fetch(`${API_BASE_URL}/households/`, { credentials: 'include' });
  if (!response.ok) throw new Error('Failed to fetch households');
  return response.json();
};

export const getHouseholdSummary = async (): Promise<HouseholdSummary> => {
  const response = await fetch(`${API_BASE_URL}/households/summary`, { credentials: 'include' });
  if (!response.ok) throw new Error('Failed to fetch the household summary');
  return response.json();
};

export const updateHousehold = async (id: number, update: HouseholdUpdate): Promise<Household> => {
  const response = await send('PUT', `/households/${id}`, update);
  if (!response.ok) throw await failure(response, 'Failed to save the household.');
  return response.json();
};

export const addHouseholdMember = async (id: number, member: NewHouseholdMember): Promise<void> => {
  const response = await send('POST', `/households/${id}/members`, member);
  if (!response.ok) throw await failure(response, 'Failed to add household member.');
};

/** Sends the invitation again to someone who has not activated the account. The link of the earlier mail stops working. */
export const sendInvitation = async (residentId: number): Promise<void> => {
  const response = await fetch(`${API_BASE_URL}/residents/${residentId}/send-invitation`, {
    method: 'POST',
    credentials: 'include',
  });
  if (!response.ok) throw await failure(response, 'Failed to send the invitation.');
};

/** A new household starts with its main member: a resident who is invited by mail. */
export const createHousehold = async (household: NewHousehold): Promise<void> => {
  const { start_date, ...invitation } = household;
  const response = await send('POST', '/residents/', {
    ...invitation,
    roles: ['resident'],
    residency_start_date: start_date,
  });
  if (!response.ok) throw await failure(response, 'Failed to add the household.');
};
