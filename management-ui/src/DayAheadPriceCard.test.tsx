import { screen } from "@testing-library/react";
import dayjs from "dayjs";
import { beforeEach, describe, expect, it, vi } from "vitest";
import DayAheadPriceCard from "./components/DayAheadPriceCard";
import { parseUtc } from "./utils/dates";
import { json, mockFetch } from "./test/mockFetch";
import { renderWithProviders } from "./test/render";

// The charts need a canvas, which jsdom does not have. The card passes them the points, so show those.
vi.mock("@ant-design/charts", () => ({
  Line: ({ data }: { data: { time: string; price: number }[] }) => (
    <div data-testid="price-chart">{data.map((point) => `${point.time}=${point.price.toFixed(2)}`).join(",")}</div>
  ),
  Column: ({ data }: { data: { time: string; power: number }[] }) => (
    <div data-testid="power-chart">{data.map((point) => `${point.time}=${point.power}`).join(",")}</div>
  ),
}));

// Times in the card are shown in local time; the expected labels follow the same rule.
const localTime = (utc: string) => dayjs(parseUtc(utc)).format("HH:mm");

// No energy tax and 21% VAT: the net price is the total without VAT.
const period = (starts_at: string, total_price_eur_kwh: number, planned_power_kw: number | null = null) => ({
  starts_at,
  market_price_eur_mwh: Math.round((total_price_eur_kwh / 1.21) * 1000),
  net_price_eur_kwh: total_price_eur_kwh / 1.21,
  energy_tax_eur_kwh: 0,
  vat_percent: 21,
  vat_eur_kwh: total_price_eur_kwh - total_price_eur_kwh / 1.21,
  total_price_eur_kwh,
  planned_power_kw,
  planned_energy_kwh: planned_power_kw === null ? null : planned_power_kw / 4,
});

const fixedTariffPrices = {
  price_type: "normaal_dal",
  window_start: "2026-11-29T10:00:00",
  window_end: "2026-11-30T10:00:00",
  deadline: null,
  prices_until: "2026-11-30T10:00:00",
  target_kwh: 0,
  planned_kwh: null,
  feasible: null,
  max_power_kw: null,
  periods: [
    period("2026-11-29T10:00:00", 0.121),
    period("2026-11-29T10:15:00", 0.242),
    period("2026-11-29T10:30:00", 0.18),
  ],
};

const dayAheadPrices = {
  ...fixedTariffPrices,
  price_type: "day_ahead_15min",
  deadline: "2026-11-29T06:00:00",
  target_kwh: 2,
  planned_kwh: 2,
  feasible: true,
  max_power_kw: 4,
  periods: [
    period("2026-11-29T10:00:00", 0.121, 4),
    period("2026-11-29T10:15:00", 0.242, 0),
    period("2026-11-29T10:30:00", 0.18, 4),
  ],
};

beforeEach(() => {
  vi.spyOn(console, "error").mockImplementation(() => {});
});

describe("DayAheadPriceCard", () => {
  it("shows the total prices in cents per kWh, with the cheapest and the most expensive period", async () => {
    mockFetch({ "GET /day-ahead-prices/next-24h": json(fixedTariffPrices) });

    renderWithProviders(<DayAheadPriceCard />);

    expect(await screen.findByText(new RegExp(`Cheapest 12\\.10 ct/kWh at ${localTime("2026-11-29T10:00:00")}`))).toBeInTheDocument();
    expect(screen.getByText(new RegExp(`most expensive 24\\.20 ct/kWh at ${localTime("2026-11-29T10:15:00")}`))).toBeInTheDocument();
    expect(screen.getByTestId("price-chart")).toHaveTextContent(`${localTime("2026-11-29T10:15:00")}=24.20`);
  });

  it("splits the price of the current period into net price, energy tax and VAT", async () => {
    mockFetch({ "GET /day-ahead-prices/next-24h": json(fixedTariffPrices) });

    renderWithProviders(<DayAheadPriceCard />);

    // The first period is 0.121 in total: 0.10 net, no energy tax, 0.021 VAT.
    expect(await screen.findByText(/Now: net 10\.00 \+ energy tax 0\.00 \+ VAT 2\.10 =/)).toBeInTheDocument();
    expect(screen.getByText("12.10 ct/kWh")).toBeInTheDocument();
  });

  it("shows the normaal and dal price type and no plan or power chart", async () => {
    mockFetch({ "GET /day-ahead-prices/next-24h": json(fixedTariffPrices) });

    renderWithProviders(<DayAheadPriceCard />);

    expect(await screen.findByText("Normaal and dal")).toBeInTheDocument();
    expect(screen.queryByTestId("power-chart")).not.toBeInTheDocument();
    expect(screen.queryByText(/Planned/)).not.toBeInTheDocument();
  });

  it("shows the plan with its power per period when the day ahead 15 min price type is active", async () => {
    mockFetch({ "GET /day-ahead-prices/next-24h": json(dayAheadPrices) });

    renderWithProviders(<DayAheadPriceCard />);

    const deadline = localTime("2026-11-29T06:00:00");
    expect(await screen.findByText(new RegExp(`Planned 2\\.00 of 2\\.00 kWh before ${deadline} at up to 4\\.00 kW`))).toBeInTheDocument();
    expect(screen.getByText("On target")).toBeInTheDocument();
    expect(screen.getByTestId("power-chart")).toHaveTextContent(`${localTime("2026-11-29T10:00:00")}=4`);
  });

  it("says when the target cannot be reached before the deadline", async () => {
    mockFetch({
      "GET /day-ahead-prices/next-24h": json({ ...dayAheadPrices, planned_kwh: 1, feasible: false }),
    });

    renderWithProviders(<DayAheadPriceCard />);

    expect(await screen.findByText(`Target not reachable before ${localTime("2026-11-29T06:00:00")}`)).toBeInTheDocument();
  });

  it("does not judge the plan while the prices do not reach the deadline yet", async () => {
    mockFetch({
      "GET /day-ahead-prices/next-24h": json({ ...dayAheadPrices, feasible: null, prices_until: "2026-11-29T12:00:00" }),
    });

    renderWithProviders(<DayAheadPriceCard />);

    expect(await screen.findByText("Plan partial until the prices are known")).toBeInTheDocument();
    expect(screen.getByText(new RegExp(`Prices are known until ${localTime("2026-11-29T12:00:00")}`))).toBeInTheDocument();
  });

  it("says that no prices are stored yet", async () => {
    mockFetch({ "GET /day-ahead-prices/next-24h": json({ ...fixedTariffPrices, periods: [] }) });

    renderWithProviders(<DayAheadPriceCard />);

    expect(await screen.findByText("No day-ahead prices stored yet")).toBeInTheDocument();
  });

  it("tells the user when the prices cannot be loaded", async () => {
    mockFetch({ "GET /day-ahead-prices/next-24h": json({}, 500) });

    renderWithProviders(<DayAheadPriceCard />);

    expect(await screen.findByText("Failed to load the day-ahead prices.")).toBeInTheDocument();
  });
});
