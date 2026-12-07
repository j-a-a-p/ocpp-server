import { API_BASE_URL } from "../config";

export interface ChargingProfileChoice {
  id: number;
  name: string;
  /** What the schedule does, for example "11 kW, no charging between 16:00 and 22:00". */
  summary: string;
}

export interface MyChargingProfile {
  selected_id: number;
  profiles: ChargingProfileChoice[];
}

export const getMyChargingProfile = async (): Promise<MyChargingProfile> => {
  const response = await fetch(`${API_BASE_URL}/charging-profiles/mine`, {
    credentials: "include",
  });
  if (!response.ok) {
    throw new Error("Failed to fetch the charging profile");
  }
  return response.json();
};

export const selectChargingProfile = async (profileId: number): Promise<MyChargingProfile> => {
  const response = await fetch(`${API_BASE_URL}/charging-profiles/mine`, {
    method: "PUT",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ profile_id: profileId }),
  });
  if (!response.ok) {
    throw new Error("Failed to change the charging profile");
  }
  return response.json();
};
