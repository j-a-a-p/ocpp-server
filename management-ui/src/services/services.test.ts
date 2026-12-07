import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { json, mockFetch } from "../test/mockFetch";
import { getAllChargeTransactions } from "./chargeTransactionService";
import { chargingCostService } from "./chargingCostService";
import { chargingProfileService } from "./chargingProfileService";
import { getPowerLogAnalytics } from "./powerLogService";
import { getStations } from "./stationService";

beforeEach(() => {
  vi.spyOn(console, "error").mockImplementation(() => {});
  vi.spyOn(console, "log").mockImplementation(() => {});
});

afterEach(() => vi.restoreAllMocks());

describe("getAllChargeTransactions", () => {
  it("reads every charge with the cookie", async () => {
    const fetchMock = mockFetch({ "GET /charge-transactions/all": json([{ id: 1 }]) });

    expect(await getAllChargeTransactions()).toEqual([{ id: 1 }]);
    expect(fetchMock.mock.calls[0][1]).toMatchObject({ credentials: "include" });
  });

  it("fails with the status of the response", async () => {
    mockFetch({ "GET /charge-transactions/all": json({}, 401) });

    await expect(getAllChargeTransactions()).rejects.toThrow("HTTP error! status: 401");
  });
});

describe("getStations", () => {
  it("reads the stations of the window with the cookie", async () => {
    const overview = { generated_at: "2026-11-22T12:00:00Z", window_start: "2026-11-21T12:00:00Z", window_hours: 24, online_count: 0, stations: [] };
    const fetchMock = mockFetch({ "GET /stations/": json(overview) });

    expect(await getStations(24)).toEqual(overview);
    expect(String(fetchMock.mock.calls[0][0])).toMatch(/\/stations\/\?hours=24$/);
    expect(fetchMock.mock.calls[0][1]).toMatchObject({ credentials: "include" });
  });

  it("fails on an error", async () => {
    mockFetch({ "GET /stations/": json({}, 401) });

    await expect(getStations(24)).rejects.toThrow("Failed to fetch stations");
  });
});

describe("getPowerLogAnalytics", () => {
  it("reads the analytics with the cookie", async () => {
    const analytics = { current_year_summary: {}, monthly_data: [], hourly_by_year: [] };
    const fetchMock = mockFetch({ "GET /power-logs/analytics": json(analytics) });

    expect(await getPowerLogAnalytics()).toEqual(analytics);
    expect(String(fetchMock.mock.calls[0][0])).toMatch(/\/power-logs\/analytics$/);
    expect(fetchMock.mock.calls[0][1]).toMatchObject({ credentials: "include" });
  });

  it("fails on an error", async () => {
    mockFetch({ "GET /power-logs/analytics": json({}, 500) });

    await expect(getPowerLogAnalytics()).rejects.toThrow("Failed to fetch PowerLog data");
  });
});

describe("chargingCostService", () => {
  it("lists the prices", async () => {
    const price = { id: 1, price_type: "normaal", total_price_eur_kwh: 0.3, energy_tax_eur_kwh: 0, vat_percent: 21, vat_eur_kwh: 0.0521, net_price_eur_kwh: 0.2479, end_date: null, created: "2026-01-01T00:00:00" };
    mockFetch({ "GET /charging-costs/": json([price]) });

    expect(await chargingCostService.getAllChargingCosts()).toEqual([price]);
  });

  it("reads the active price", async () => {
    mockFetch({ "GET /charging-costs/active": json({ id: 1, kwh_price: 0.3 }) });

    expect((await chargingCostService.getActiveChargingCost()).kwh_price).toBe(0.3);
  });

  it("creates a price", async () => {
    const fetchMock = mockFetch({ "POST /charging-costs/": json([{ id: 2, price_type: "normaal", total_price_eur_kwh: 0.45 }]) });

    await chargingCostService.createChargingCost({ kwh_price: 0.45, kwh_price_dal: 0.44, start_date: "2026-12-01" });

    expect(fetchMock.mock.calls[0][1]).toMatchObject({
      method: "POST",
      credentials: "include",
      body: JSON.stringify({ kwh_price: 0.45, kwh_price_dal: 0.44, start_date: "2026-12-01" }),
    });
  });

  it("sends the energy tax and the VAT of the price", async () => {
    const fetchMock = mockFetch({ "POST /charging-costs/": json([]) });

    await chargingCostService.createChargingCost({ kwh_price: 0.45, start_date: "2026-12-01", energy_tax_eur_kwh: 0.1, vat_percent: 21 });

    expect(JSON.parse(String(fetchMock.mock.calls[0][1]?.body))).toEqual({
      kwh_price: 0.45,
      start_date: "2026-12-01",
      energy_tax_eur_kwh: 0.1,
      vat_percent: 21,
    });
  });

  it("fails with the reason of the API", async () => {
    mockFetch({ "POST /charging-costs/": json({ detail: "kWh price must be positive" }, 400) });

    await expect(chargingCostService.createChargingCost({ kwh_price: 0, start_date: "2026-12-01" })).rejects.toThrow(
      "kWh price must be positive"
    );
  });

  it("fails with a general message when the API gives no reason", async () => {
    mockFetch({ "POST /charging-costs/": new Response("oops", { status: 500 }) });

    await expect(chargingCostService.createChargingCost({ kwh_price: 1, start_date: "2026-12-01" })).rejects.toThrow(
      "Failed to create charging cost"
    );
  });
});

describe("chargingProfileService", () => {
  const profile = {
    id: 4, name: "standard", profile_type: "power_schedule", status: "Active", is_default: true,
    summary: "11 kW, no charging between 16:00 and 22:00", unavailable_reason: null, periods: [],
  };

  it("lists the profiles", async () => {
    mockFetch({ "GET /charging-profiles/": json([profile]) });

    expect(await chargingProfileService.getProfiles()).toEqual([profile]);
  });

  it("fails when the profiles cannot be read", async () => {
    mockFetch({ "GET /charging-profiles/": json({}, 500) });

    await expect(chargingProfileService.getProfiles()).rejects.toThrow("Failed to fetch charging profiles");
  });

  it("only reads: there is no way to change a profile", () => {
    expect(Object.keys(chargingProfileService)).toEqual(["getProfiles"]);
  });
});
