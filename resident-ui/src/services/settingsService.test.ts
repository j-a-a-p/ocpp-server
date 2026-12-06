import { afterEach, describe, expect, it, vi } from "vitest";
import { json, mockFetch, requests } from "../test/mockFetch";
import { getSettings } from "./settingsService";

describe("getSettings", () => {
  afterEach(() => vi.restoreAllMocks());

  it("reads the settings with the cookie", async () => {
    const fetchMock = mockFetch({ "GET /settings/": json({ petrol_price_eur_liter: 2, updated_at: "2026-12-06T10:00:00" }) });

    expect((await getSettings()).petrol_price_eur_liter).toBe(2);
    expect(requests(fetchMock)[0]).toMatch(/\/settings\/$/);
    expect(fetchMock.mock.calls[0][1]).toMatchObject({ credentials: "include" });
  });

  it("fails when the server answers with an error", async () => {
    mockFetch({ "GET /settings/": json({ detail: "nope" }, 401) });

    await expect(getSettings()).rejects.toThrow("Failed to fetch the settings");
  });
});
