import { screen, within } from "@testing-library/react";
import dayjs from "dayjs";
import { beforeEach, describe, expect, it, vi } from "vitest";
import PriceComparisonCard from "./components/PriceComparisonCard";
import { parseUtc } from "./utils/dates";
import { json, mockFetch } from "./test/mockFetch";
import { renderWithProviders } from "./test/render";

const tariff = (price_type: "normaal" | "dal", total: number, energy_tax: number) => ({
  id: price_type === "normaal" ? 1 : 2,
  price_type,
  total_price_eur_kwh: total,
  energy_tax_eur_kwh: energy_tax,
  vat_percent: 21,
  vat_eur_kwh: total - total / 1.21,
  net_price_eur_kwh: total / 1.21 - energy_tax,
  end_date: null,
  created: "2026-11-01T08:00:00",
});

// 0.363 = (0.20 + 0.10) * 1.21 and 0.242 = (0.10 + 0.10) * 1.21
const active = {
  id: 1,
  kwh_price: 0.363,
  kwh_price_dal: 0.242,
  end_date: null,
  created: "2026-11-01T08:00:00",
  current_tariff: "normaal",
  current_kwh_price: 0.363,
  normaal: tariff("normaal", 0.363, 0.1),
  dal: tariff("dal", 0.242, 0.1),
};

const period = {
  starts_at: "2026-11-29T10:00:00",
  market_price_eur_mwh: 150,
  net_price_eur_kwh: 0.17,
  energy_tax_eur_kwh: 0.1,
  vat_percent: 21,
  vat_eur_kwh: 0.0567,
  total_price_eur_kwh: 0.3267,
  planned_power_kw: null,
  planned_energy_kwh: null,
};

const dayAhead = {
  price_type: "day_ahead_15min",
  window_start: "2026-11-29T10:00:00",
  window_end: "2026-11-30T10:00:00",
  deadline: null,
  prices_until: null,
  target_kwh: 0,
  planned_kwh: null,
  feasible: null,
  max_power_kw: null,
  periods: [period],
};

const rowsOf = () =>
  within(screen.getByRole("table"))
    .getAllByRole("row")
    .slice(1)
    .map((row) => within(row).getAllByRole("cell").map((cell) => cell.textContent));

beforeEach(() => {
  vi.spyOn(console, "error").mockImplementation(() => {});
});

describe("PriceComparisonCard", () => {
  it("shows normaal, dal and the current day ahead 15 min period split the same way", async () => {
    mockFetch({ "GET /charging-costs/active": json(active), "GET /day-ahead-prices/next-24h": json(dayAhead) });

    renderWithProviders(<PriceComparisonCard />);

    await screen.findByText("€0.3630");
    const periodTime = dayjs(parseUtc(period.starts_at)).format("HH:mm");
    expect(rowsOf()).toEqual([
      ["Normaal In force now", "€0.2000", "€0.1000", "€0.0630 (21%)", "€0.3630"],
      ["Dal In force now", "€0.1000", "€0.1000", "€0.0420 (21%)", "€0.2420"],
      [`Day ahead 15 min Period of ${periodTime}`, "€0.1700", "€0.1000", "€0.0567 (21%)", "€0.3267"],
    ]);
  });

  it("still shows the tariffs when no day-ahead price is stored", async () => {
    mockFetch({
      "GET /charging-costs/active": json(active),
      "GET /day-ahead-prices/next-24h": json({ ...dayAhead, periods: [] }),
    });

    renderWithProviders(<PriceComparisonCard />);

    await screen.findByText("€0.3630");
    expect(rowsOf().map((row) => row[0])).toEqual(["Normaal In force now", "Dal In force now"]);
  });

  it("still shows the day-ahead price when no tariff is active", async () => {
    mockFetch({
      "GET /charging-costs/active": json({ detail: "No active charging cost found" }, 404),
      "GET /day-ahead-prices/next-24h": json(dayAhead),
    });

    renderWithProviders(<PriceComparisonCard />);

    await screen.findByText("€0.3267");
    expect(rowsOf()).toHaveLength(1);
  });
});
