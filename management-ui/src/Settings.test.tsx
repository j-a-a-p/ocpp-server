import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import dayjs from "dayjs";
import { beforeEach, describe, expect, it, vi } from "vitest";
import Settings from "./Settings";
import { json, mockFetch, requests } from "./test/mockFetch";
import { renderWithProviders } from "./test/render";

vi.mock("./contexts/AuthContext", () => ({
  useAuth: () => ({
    isAuthenticated: true,
    isLoading: false,
    serverAvailable: true,
    noAccess: false,
    checkAuth: async () => {},
    logout: async () => {},
  }),
}));

// A price as the API sends it: the total, the two taxes in it, and the net price calculated from them.
const price = (
  id: number,
  price_type: "normaal" | "dal",
  total: number,
  end_date: string | null,
  created: string,
  energy_tax = 0,
  vat_percent = 21
) => ({
  id,
  price_type,
  total_price_eur_kwh: total,
  energy_tax_eur_kwh: energy_tax,
  vat_percent,
  vat_eur_kwh: total - total / (1 + vat_percent / 100),
  net_price_eur_kwh: total / (1 + vat_percent / 100) - energy_tax,
  end_date,
  created,
});

const prices = [
  price(3, "normaal", 0.31, null, "2026-11-01T08:00:00"),
  price(4, "dal", 0.3, null, "2026-11-01T08:00:00"),
  price(1, "normaal", 0.25, "2026-10-31", "2026-01-01T08:00:00"),
];

// The price comparison and the energy price cards on the same page load their own data. The active price is
// listed first: "GET /charging-costs/" would also match "GET /charging-costs/active".
const energyPriceRoute = {
  "GET /charging-costs/active": json({ detail: "No active charging cost found" }, 404),
  "GET /energy-price": json({
    price_type: "normaal_dal", energy_target_kwh: 0, deadline_time: "07:00", markup_eur_kwh: 0, energy_tax_eur_kwh: 0,
    vat_percent: 21, updated_at: "2026-11-01T08:00:00", max_power_kw: null,
  }),
  "GET /settings/": json({ petrol_price_eur_liter: 2, updated_at: "2026-11-01T08:00:00" }),
  "GET /pricing-strategies/schedule": json([]),
  "GET /pricing-strategies/": json([]),
  "GET /auth/sessions": json([]),
};

// The first table is the one of the charging costs; the comparison card has its own.
const rowsOf = () =>
  within(screen.getAllByRole("table")[0])
    .getAllByRole("row")
    .slice(1)
    .map((row) => within(row).getAllByRole("cell").map((cell) => cell.textContent));

beforeEach(() => {
  vi.spyOn(console, "error").mockImplementation(() => {});
  vi.spyOn(console, "log").mockImplementation(() => {});
});

describe("Settings", () => {
  it("lists every price with its net price, energy tax, VAT and total, and marks the current ones", async () => {
    mockFetch({ ...energyPriceRoute, "GET /charging-costs/": json(prices) });

    renderWithProviders(<Settings />);

    await screen.findByText("€0.3100");
    expect(screen.getByText("Devices")).toBeInTheDocument();
    expect(screen.getByText("No devices are signed in")).toBeInTheDocument();
    const rows = rowsOf();
    // 0.31 / 1.21 = 0.2562 net and 0.0538 VAT; the energy tax of a price that was entered without one is 0.
    expect(rows[0].slice(0, 6)).toEqual(["Normaal", "€0.2562", "€0.0000", "€0.0538 (21%)", "€0.3100", "Current"]);
    expect(rows[1].slice(0, 6)).toEqual(["Dal", "€0.2479", "€0.0000", "€0.0521 (21%)", "€0.3000", "Current"]);
    expect(rows[2].slice(0, 6)).toEqual(["Normaal", "€0.2066", "€0.0000", "€0.0434 (21%)", "€0.2500", "2026-10-31"]);
  });

  it("takes the energy tax out of the net price", async () => {
    // 0.363 = (0.20 + 0.10) * 1.21
    mockFetch({ ...energyPriceRoute, "GET /charging-costs/": json([price(5, "normaal", 0.363, null, "2026-11-01T08:00:00", 0.1)]) });

    renderWithProviders(<Settings />);

    await screen.findByText("€0.3630");
    expect(rowsOf()[0].slice(0, 5)).toEqual(["Normaal", "€0.2000", "€0.1000", "€0.0630 (21%)", "€0.3630"]);
  });

  it("marks a price that starts after today as a future price, not as current", async () => {
    // The price before it ends on a day in the future, so the new price starts after today.
    const endsInFuture = dayjs().add(4, "day").format("YYYY-MM-DD");
    mockFetch({
      ...energyPriceRoute,
      "GET /charging-costs/": json([
        price(3, "normaal", 0.35, null, "2026-11-22T08:00:00"),
        price(2, "normaal", 0.31, endsInFuture, "2026-11-01T08:00:00"),
      ]),
    });

    renderWithProviders(<Settings />);

    await screen.findByText("€0.3500");
    const rows = rowsOf();
    expect(rows[0][5]).toBe("Future price");
    expect(rows[1][5]).toBe(endsInFuture);
    expect(screen.queryByText("Current")).not.toBeInTheDocument();
  });

  it("tells the user when the prices cannot be loaded", async () => {
    mockFetch({ ...energyPriceRoute, "GET /charging-costs/": json({}, 500) });

    renderWithProviders(<Settings />);

    expect(await screen.findByText("Failed to load charging costs.")).toBeInTheDocument();
  });

  it("sends a new price with its energy tax, VAT and start date and reloads the list", async () => {
    const fetchMock = mockFetch({
      ...energyPriceRoute,
      "GET /charging-costs/": json(prices),
      "POST /charging-costs/": json([price(6, "normaal", 0.4, null, "2026-11-22T08:00:00"), price(7, "dal", 0.39, null, "2026-11-22T08:00:00")], 201),
    });
    renderWithProviders(<Settings />);
    await screen.findByText("€0.3100");

    await userEvent.click(screen.getByRole("button", { name: /new price/i }));
    await userEvent.type(await screen.findByPlaceholderText("0.3000"), "0.4");
    await userEvent.type(screen.getByPlaceholderText("0.2900"), "0.39");
    await userEvent.type(screen.getByPlaceholderText("Select start date"), "2026-11-22{Enter}");
    await userEvent.click(screen.getByRole("button", { name: "Add price" }));

    expect(await screen.findByText("Charging cost added")).toBeInTheDocument();
    const post = fetchMock.mock.calls.find(([, init]) => init?.method === "POST")!;
    expect(JSON.parse(String(post[1]?.body))).toEqual({
      kwh_price: 0.4,
      kwh_price_dal: 0.39,
      start_date: "2026-11-22",
      energy_tax_eur_kwh: 0,
      vat_percent: 21,
    });
    await waitFor(() =>
      expect(requests(fetchMock).filter((request) => request.startsWith("GET") && request.endsWith("/charging-costs/"))).toHaveLength(2)
    );
  });

  it("sends the energy tax and VAT that were entered", async () => {
    const fetchMock = mockFetch({
      ...energyPriceRoute,
      "GET /charging-costs/": json(prices),
      "POST /charging-costs/": json([], 201),
    });
    renderWithProviders(<Settings />);
    await screen.findByText("€0.3100");

    await userEvent.click(screen.getByRole("button", { name: /new price/i }));
    await userEvent.type(await screen.findByPlaceholderText("0.3000"), "0.4");
    await userEvent.type(screen.getByPlaceholderText("0.2900"), "0.39");
    const tax = screen.getByLabelText("Energy tax per kWh");
    await userEvent.clear(tax);
    await userEvent.type(tax, "0.1");
    await userEvent.tab();
    await userEvent.type(screen.getByPlaceholderText("Select start date"), "2026-11-22{Enter}");
    await userEvent.click(screen.getByRole("button", { name: "Add price" }));

    expect(await screen.findByText("Charging cost added")).toBeInTheDocument();
    const post = fetchMock.mock.calls.find(([, init]) => init?.method === "POST")!;
    expect(JSON.parse(String(post[1]?.body))).toMatchObject({ energy_tax_eur_kwh: 0.1, vat_percent: 21 });
  });

  it("calculates the net price of the new prices as the user types", async () => {
    mockFetch({ ...energyPriceRoute, "GET /charging-costs/": json(prices) });
    renderWithProviders(<Settings />);
    await screen.findByText("€0.3100");

    await userEvent.click(screen.getByRole("button", { name: /new price/i }));
    await userEvent.type(await screen.findByPlaceholderText("0.3000"), "0.363");
    await userEvent.type(screen.getByPlaceholderText("0.2900"), "0.242");
    const tax = screen.getByLabelText("Energy tax per kWh");
    await userEvent.clear(tax);
    await userEvent.type(tax, "0.1");
    await userEvent.tab();

    // 0.363 = (0.20 + 0.10) * 1.21 and 0.242 = (0.10 + 0.10) * 1.21
    await waitFor(() => expect(screen.getByText("Normaal: €0.2000 / kWh")).toBeInTheDocument());
    expect(screen.getByText("Dal: €0.1000 / kWh")).toBeInTheDocument();
  });

  it("does not send a price without a value or a date", async () => {
    const fetchMock = mockFetch({ ...energyPriceRoute, "GET /charging-costs/": json(prices) });
    renderWithProviders(<Settings />);
    await screen.findByText("€0.3100");

    await userEvent.click(screen.getByRole("button", { name: /new price/i }));
    await userEvent.click(await screen.findByRole("button", { name: "Add price" }));

    expect(await screen.findByText("Please enter kWh price")).toBeInTheDocument();
    expect(screen.getByText("Please enter dal kWh price")).toBeInTheDocument();
    expect(screen.getByText("Please select start date")).toBeInTheDocument();
    expect(requests(fetchMock).filter((request) => request.startsWith("POST"))).toEqual([]);
  });

  it("shows the reason when the server refuses the price", async () => {
    mockFetch({
      ...energyPriceRoute,
      "GET /charging-costs/": json(prices),
      "POST /charging-costs/": json({ detail: "Start date must be after the last end date" }, 400),
    });
    renderWithProviders(<Settings />);
    await screen.findByText("€0.3100");

    await userEvent.click(screen.getByRole("button", { name: /new price/i }));
    await userEvent.type(await screen.findByPlaceholderText("0.3000"), "0.4");
    await userEvent.type(screen.getByPlaceholderText("0.2900"), "0.39");
    await userEvent.type(screen.getByPlaceholderText("Select start date"), "2026-11-22{Enter}");
    await userEvent.click(screen.getByRole("button", { name: "Add price" }));

    expect(await screen.findByText("Start date must be after the last end date")).toBeInTheDocument();
  });
});
