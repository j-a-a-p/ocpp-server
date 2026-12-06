import { API_BASE_URL } from '../config';
import type { LocationInfo } from '../utils/location';

/**
 * Where a location stands with its main member: active (the account is activated), invited (the invitation can
 * still be used), expired (the invitation can no longer be used) or not invited (nobody lives there or moves in).
 */
export type Invitation = 'active' | 'invited' | 'expired' | 'not_invited';

/** A location with how it is used. */
export interface Location extends LocationInfo {
  /** All households that ever lived there. */
  household_count: number;
  /** The household that lives there today, if any. */
  current_household_id: number | null;
  invitation: Invitation;
  /** The main member of the household that lives there, else of the one that moves in next. */
  main_member_id: number | null;
  main_member_name: string | null;
  main_member_email: string | null;
}

/** What a manager enters: an address, a description, or both. */
export interface LocationFields {
  street_name: string | null;
  house_number: string | null;
  house_number_suffix: string | null;
  zip_code: string | null;
  city: string | null;
  description: string | null;
}

/** The reason the server gives for a refusal, or the fallback. */
const failure = async (response: Response, fallback: string): Promise<Error> => {
  const errorData = await response.json().catch(() => ({}));
  return new Error(typeof errorData.detail === 'string' ? errorData.detail : fallback);
};

const send = (method: string, path: string, body?: unknown) =>
  fetch(`${API_BASE_URL}${path}`, {
    method,
    headers: { 'Content-Type': 'application/json' },
    credentials: 'include',
    body: body === undefined ? undefined : JSON.stringify(body),
  });

export const getLocations = async (): Promise<Location[]> => {
  const response = await fetch(`${API_BASE_URL}/locations/`, { credentials: 'include' });
  if (!response.ok) throw new Error('Failed to fetch locations');
  return response.json();
};

export const createLocation = async (fields: LocationFields): Promise<Location> => {
  const response = await send('POST', '/locations/', fields);
  if (!response.ok) throw await failure(response, 'Failed to add the location.');
  return response.json();
};

export const updateLocation = async (id: number, fields: LocationFields): Promise<Location> => {
  const response = await send('PUT', `/locations/${id}`, fields);
  if (!response.ok) throw await failure(response, 'Failed to save the location.');
  return response.json();
};

export const deleteLocation = async (id: number): Promise<void> => {
  const response = await send('DELETE', `/locations/${id}`);
  if (!response.ok) throw await failure(response, 'Failed to remove the location.');
};
