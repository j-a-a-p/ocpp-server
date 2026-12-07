import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import { json, mockFetch } from "./test/mockFetch";
import { ThemeProvider } from "./theme/ThemeProvider";

// The charts need a canvas, which jsdom does not have. The page passes them the data, so show that.
vi.mock("@ant-design/charts", () => ({
  Column: ({ data }: { data: { month: string; who: string; energy: number }[] }) => (
    <div data-testid="total-chart">{data.map((point) => `${point.month} ${point.who}=${point.energy}`).join(",")}</div>
  ),
  Pie: ({ data }: { data: { type: string; cost: number }[] }) => (
    <div data-testid="cost-pie">{data.map((slice) => `${slice.type}=${slice.cost}`).join(",")}</div>
  ),
  DualAxes: ({ data }: { data: { month: string; energy: number; cost: number }[] }) => (
    <div data-testid="personal-chart">{data.map((point) => `${point.month} ${point.energy}kWh=${point.cost}`).join(",")}</div>
  ),
}));

const signedIn = {
  resident_id: 1, email: "anna@example.com", full_name: "Anna", status: "active", roles: ["resident"],
  household_id: 1, is_main_member: true, household_head_id: null,
  residency_start_date: "2026-01-01", residency_end_date: null, residency_state: "active",
  location_id: 1,
  location: { id: 1, label: "Hoofdstraat 12", street_name: "Hoofdstraat", house_number: "12", house_number_suffix: null, zip_code: null, city: null, description: null },
};

const usage = {
  current_strategy: "day_ahead_15min",
  months: [
    { year: 2026, month: 10, month_name: "October", total_kwh: 100, my_kwh: 20, my_cost: 6, my_normaal_dal_cost: 7.5, my_day_ahead_cost: 6 },
    { year: 2026, month: 11, month_name: "November", total_kwh: 50, my_kwh: 0, my_cost: 0, my_normaal_dal_cost: 0, my_day_ahead_cost: 0 },
    { year: 2026, month: 12, month_name: "December", total_kwh: 0, my_kwh: 0, my_cost: 0, my_normaal_dal_cost: 0, my_day_ahead_cost: 0 },
  ],
};

const stack = (extra: Record<string, Response> = {}) =>
  mockFetch({
    "GET /auth/validate": json(signedIn),
    "GET /auth/sessions": json([]),
    "GET /analysis/usage": json(usage),
    "GET /charge-transactions/my-transactions": json([]),
    "GET /cards/my_cards": json({ cards: [] }),
    "GET /cards/refused": json({ detail: "No refused cards found" }, 404),
    "GET /settings/": json({ petrol_price_eur_liter: 2, updated_at: "2026-12-06T10:00:00" }),
    "GET /charging-now": json({ charging: false, price_type: "normaal_dal", rate_eur_kwh: 0.29, tariff: "dal" }),
    "GET /charging-profiles/mine": json({
      selected_id: 1,
      profiles: [
        { id: 1, name: "standard", summary: "11 kW, no charging between 16:00 and 22:00" },
        { id: 2, name: "boost", summary: "22 kW" },
      ],
    }),
    ...extra,
  });

const open = (path: string) => {
  window.history.pushState({}, "", `/resident-ui${path}`);
  return render(
    <ThemeProvider>
      <App />
    </ThemeProvider>,
  );
};

// A tile shows its value once the usage is loaded.
const expectTile = (title: string, text: string) =>
  waitFor(() => {
    const element = screen.getAllByText(title, { selector: ".ant-statistic-title" })[0].closest("div.ant-statistic") as HTMLElement;
    expect(element).toHaveTextContent(text);
  });

beforeEach(() => {
  vi.spyOn(console, "error").mockImplementation(() => {});
});

describe("resident Analysis", () => {
  it("opens from the header and goes back home", async () => {
    stack();
    open("/");
    expect(await screen.findByText("Resident portal")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Analysis" }));

    expect(await screen.findByText("Total usage per month")).toBeInTheDocument();
    expect(window.location.pathname).toBe("/resident-ui/analysis");

    await userEvent.click(screen.getByRole("link", { name: "Home" }));

    expect(await screen.findByText("Resident portal")).toBeInTheDocument();
    expect(window.location.pathname).toMatch(/^\/resident-ui\/?$/);
  });

  it("shows the total usage of everybody, your usage, your share and your cost", async () => {
    stack();

    open("/analysis");

    await expectTile("Used at the chargers", "150.0 kWh");
    await expectTile("Your usage", "20.0 kWh");
    await expectTile("Your share", "13%");
    await expectTile("Your cost", "€6.00");
  });

  it("gives the total usage chart your part and the part of the others for every month", async () => {
    stack();

    open("/analysis");

    expect(await screen.findByTestId("total-chart")).toHaveTextContent(
      "Oct 2026 You=20,Oct 2026 Others=80,Nov 2026 You=0,Nov 2026 Others=50,Dec 2026 You=0,Dec 2026 Others=0",
    );
  });

  it("gives the personal chart your usage and cost for every month", async () => {
    stack();

    open("/analysis");

    expect(await screen.findByTestId("personal-chart")).toHaveTextContent("Oct 2026 20kWh=6,Nov 2026 0kWh=0,Dec 2026 0kWh=0");
  });

  it("puts your actual cost of the past 12 months next to the cost with the other price type", async () => {
    stack();

    open("/analysis");

    expect(await screen.findByText("Your actual cost versus the other price type, past 12 months")).toBeInTheDocument();
    expect(await screen.findByTestId("cost-pie")).toHaveTextContent("Actual (Day ahead 15 min)=6,With Normaal and dal=7.5");
    expect(screen.getByText(/so the current way of billing/)).toHaveTextContent(
      "Actually billed €6.00. With normaal and dal it would have been €7.50, so the current way of billing saved €1.50 (20%).",
    );
    expect(screen.getByText("The past 12 months: Oct 2026 to Dec 2026.")).toBeInTheDocument();
  });

  it("compares with day ahead when normaal and dal is the current strategy", async () => {
    stack({ "GET /analysis/usage": json({ ...usage, current_strategy: "normaal_dal" }) });

    open("/analysis");

    expect(await screen.findByTestId("cost-pie")).toHaveTextContent("Actual (Normaal and dal)=6,With Day ahead 15 min=6");
  });

  it("says so when you have not charged but others have", async () => {
    stack({
      "GET /analysis/usage": json({ current_strategy: "day_ahead_15min", months: [{ year: 2026, month: 11, month_name: "November", total_kwh: 50, my_kwh: 0, my_cost: 0, my_normaal_dal_cost: 0, my_day_ahead_cost: 0 }] }),
    });

    open("/analysis");

    expect(await screen.findAllByText("You have not charged yet")).toHaveLength(2);
    expect(screen.queryByTestId("cost-pie")).not.toBeInTheDocument();
    expect(await screen.findByTestId("total-chart")).toBeInTheDocument();
    expect(screen.queryByTestId("personal-chart")).not.toBeInTheDocument();
  });

  it("says so when nothing has been charged yet", async () => {
    stack({ "GET /analysis/usage": json({ current_strategy: "day_ahead_15min", months: [] }) });

    open("/analysis");

    expect(await screen.findByText("No usage yet")).toBeInTheDocument();
    expect(screen.getAllByText("You have not charged yet")).toHaveLength(2);
    await expectTile("Your share", "0%");
  });

  it("tells the resident when the usage cannot be loaded", async () => {
    stack({ "GET /analysis/usage": json({ detail: "nope" }, 500) });

    open("/analysis");

    expect(await screen.findByText("Failed to load the usage")).toBeInTheDocument();
  });
});
