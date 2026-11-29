import { screen, within } from "@testing-library/react";
import dayjs from "dayjs";
import { beforeEach, describe, expect, it, vi } from "vitest";
import Dashboard from "./Dashboard";
import { json, mockFetch } from "./test/mockFetch";
import { renderWithProviders } from "./test/render";

// The charts need a canvas, which jsdom does not have.
vi.mock("@ant-design/charts", () => ({
  Line: () => <div data-testid="price-chart" />,
  Column: () => <div data-testid="power-chart" />,
}));

const charges = [
  { id: 3, station_id: "CP1", rfid: "A", created: "2026-11-20T09:00:00", final_energy_kwh: 4, resident_name: "Anna", total_cost: 1.2 },
  { id: 2, station_id: "CP1", rfid: "A", created: "2026-11-15T10:30:00", final_energy_kwh: 12, resident_name: "Bob", total_cost: 1.5 + 2.1 },
  { id: 1, station_id: "CP1", rfid: "B", created: "2026-10-02T09:00:00", final_energy_kwh: 0, resident_name: "Bob", total_cost: 0 }, // failed start
];

const meter = (timestamp: string, extra: object = {}) =>
  json({
    timestamp, connectorId: 1, transactionId: 3, context: "Sample.Periodic",
    data: { "Power.Active.Import": 7.234, "Energy.Active.Import.Register": 12.5 },
    ...extra,
  });

const inDays = (days: number) => dayjs().add(days, "day").format("YYYY-MM-DD");

const householdSummary = {
  active_households: 12,
  upcoming_households: 2,
  ended_households: 5,
  charging_households: 9,
  activity_days: 30,
  change_window_days: 30,
  changes: [
    { household_id: 1, location: "Hoofdstraat 1", change: "ends", date: inDays(-3), main_member_name: "Anna Anderson", member_count: 2 },
    { household_id: 2, location: "Kerkstraat 3 A", change: "starts", date: inDays(0), main_member_name: "Bob Brown", member_count: 1 },
    { household_id: 3, location: "Dorpsweg 8", change: "ends", date: inDays(10), main_member_name: null, member_count: 0 },
  ],
};

const noDayAheadPrices = {
  price_type: "normaal_dal", window_start: "2026-11-29T12:00:00", window_end: "2026-11-30T12:00:00", deadline: null, prices_until: null,
  target_kwh: 0, planned_kwh: null, feasible: null, max_power_kw: null, periods: [],
};

const stack = (routes: Parameters<typeof mockFetch>[0] = {}) =>
  mockFetch({
    "GET /charge-transactions/all": json(charges),
    "GET /meter_values.json": new Response("", { status: 404 }),
    "GET /households/summary": json(householdSummary),
    "GET /day-ahead-prices/next-24h": json(noDayAheadPrices),
    ...routes,
  });

// Ant Design splits a value like 7.23 into separate elements for the whole and decimal part,
// so a tile is checked by the text of the whole Statistic.
const tile = async (title: string) => (await screen.findByText(title)).closest("div.ant-statistic") as HTMLElement;

beforeEach(() => {
  vi.spyOn(console, "error").mockImplementation(() => {});
});

describe("Dashboard: charge summary", () => {
  it("adds up the charges that delivered energy", async () => {
    stack();

    renderWithProviders(<Dashboard />);

    await expect.poll(async () => (await tile("Total energy")).textContent).toContain("16.00kWh");
    expect(await tile("Charging sessions")).toHaveTextContent("2");
    expect(await tile("Total cost")).toHaveTextContent("€4.80");
    expect(await tile("Average per session")).toHaveTextContent("8.00kWh");
  });

  it("shows zeros without charges", async () => {
    stack({ "GET /charge-transactions/all": json([]) });

    renderWithProviders(<Dashboard />);

    await expect.poll(async () => (await tile("Total cost")).textContent).toContain("€0.00");
    expect(await tile("Average per session")).toHaveTextContent("0.00kWh");
  });

  it("tells the user when the charges cannot be loaded", async () => {
    stack({ "GET /charge-transactions/all": json({}, 500) });

    renderWithProviders(<Dashboard />);

    expect(await screen.findByText("Failed to load charge transactions.")).toBeInTheDocument();
  });
});

describe("Dashboard: charger status", () => {
  it("is charging when the last reading is fresh, with power, energy and the profile", async () => {
    stack({ "GET /meter_values.json": meter(new Date().toISOString(), { chargingProfile: { name: "max_power", currentMaxPower: 16 } }) });

    renderWithProviders(<Dashboard />);

    expect(await screen.findByText("Charging")).toBeInTheDocument();
    expect(await tile("Current power")).toHaveTextContent("7.23kW");
    expect(await tile("Energy imported")).toHaveTextContent("12.50kWh");
    expect(screen.getByText("max_power")).toBeInTheDocument();
    expect(screen.getByText("16.0 A")).toBeInTheDocument();
  });

  it("is available with zero power when the last reading is old", async () => {
    stack({ "GET /meter_values.json": meter(new Date(Date.now() - 5 * 60 * 1000).toISOString()) });

    renderWithProviders(<Dashboard />);

    expect(await screen.findByText("Available")).toBeInTheDocument();
    expect(await tile("Current power")).toHaveTextContent("0.00kW");
    expect(await tile("Energy imported")).toHaveTextContent("12.50kWh");
  });

  it("is unknown without data from the charger", async () => {
    stack();

    renderWithProviders(<Dashboard />);

    expect(await screen.findByText("Unknown")).toBeInTheDocument();
    expect(screen.getByText("There is no data from the charger.")).toBeInTheDocument();
  });
});

describe("Dashboard: households", () => {
  it("counts the households that live there and the ones that charged in the last 30 days", async () => {
    stack();

    renderWithProviders(<Dashboard />);

    await expect.poll(async () => (await tile("Households")).textContent).toContain("12");
    expect(await tile("Charging, last 30 days")).toHaveTextContent("9");
  });

  it("lists the residencies that start or end around today, in order, with when and who", async () => {
    stack();

    renderWithProviders(<Dashboard />);

    const rows = await screen.findAllByText(/^(Hoofdstraat 1|Kerkstraat 3 A|Dorpsweg 8)$/);
    expect(rows.map((row) => row.textContent)).toEqual(["Hoofdstraat 1", "Kerkstraat 3 A", "Dorpsweg 8"]);
    const ended = rows[0].closest("div.ant-flex")!.parentElement as HTMLElement;
    expect(within(ended).getByText("Ends")).toBeInTheDocument();
    expect(within(ended).getByText("3 days ago")).toBeInTheDocument();
    expect(within(ended).getByText("Anna Anderson · 2 people")).toBeInTheDocument();
    const starting = rows[1].closest("div.ant-flex")!.parentElement as HTMLElement;
    expect(within(starting).getByText("Starts")).toBeInTheDocument();
    expect(within(starting).getByText("today")).toBeInTheDocument();
    expect(within(starting).getByText("Bob Brown · 1 person")).toBeInTheDocument();
    const later = rows[2].closest("div.ant-flex")!.parentElement as HTMLElement;
    expect(within(later).getByText("in 10 days")).toBeInTheDocument();
    expect(within(later).getByText("0 people")).toBeInTheDocument();
    expect(screen.getByText("30 days back and ahead")).toBeInTheDocument();
  });

  it("says so when no residency changes", async () => {
    stack({ "GET /households/summary": json({ ...householdSummary, changes: [] }) });

    renderWithProviders(<Dashboard />);

    expect(await screen.findByText("No residency starts or ends within 30 days of today")).toBeInTheDocument();
  });

  it("tells the user when the households cannot be loaded", async () => {
    stack({ "GET /households/summary": json({}, 500) });

    renderWithProviders(<Dashboard />);

    expect(await screen.findByText("Failed to load the households.")).toBeInTheDocument();
  });
});
