import { screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import Analysis from "./Analysis";
import { json, mockFetch } from "./test/mockFetch";
import { renderWithProviders } from "./test/render";

// The chart needs a canvas, which jsdom does not have. The page passes it the two costs, so show those.
vi.mock("@ant-design/charts", () => ({
  Pie: ({ data }: { data: { type: string; cost: number }[] }) => (
    <div data-testid="cost-pie">{data.map((slice) => `${slice.type}=${slice.cost}`).join(",")}</div>
  ),
}));

const month = (year: number, number: number, name: string, values = {}) => ({
  year,
  month: number,
  month_name: name,
  energy_kwh: 0,
  normaal_dal_cost: 0,
  day_ahead_cost: 0,
  billed_cost: 0,
  billed_strategy: null,
  day_ahead_coverage: 1,
  ...values,
});

const analysis = {
  current_strategy: "day_ahead_15min",
  charges_from: "2026-10-05",
  day_ahead_prices_from: "2026-10-05",
  day_ahead_prices_until: "2026-12-07",
  months: [
    month(2026, 10, "October", { energy_kwh: 100, normaal_dal_cost: 30, day_ahead_cost: 25, billed_cost: 30, billed_strategy: "normaal_dal" }),
    month(2026, 11, "November", {
      energy_kwh: 50, normaal_dal_cost: 15, day_ahead_cost: 17.5, billed_cost: 17.5, billed_strategy: "day_ahead_15min", day_ahead_coverage: 0.5,
    }),
    month(2026, 12, "December"),
  ],
};

const rowsOf = () =>
  within(screen.getByRole("table"))
    .getAllByRole("row")
    .slice(1)
    .map((row) => within(row).getAllByRole("cell").map((cell) => cell.textContent));

const tile = async (title: string) =>
  (await screen.findAllByText(title, { selector: ".ant-statistic-title" }))[0].closest("div.ant-statistic") as HTMLElement;

beforeEach(() => {
  vi.spyOn(console, "error").mockImplementation(() => {});
});

describe("Analysis", () => {
  it("compares every month by each pricing strategy, newest month first, with the totals", async () => {
    mockFetch({ "GET /analysis/strategy-costs": json(analysis) });

    renderWithProviders(<Analysis />);

    await screen.findByText("Month by month");
    expect(rowsOf()).toEqual([
      ["Nov 2026", "50.0 kWh", "€15.00", "€17.50", "+€2.50", "€17.50Day ahead 15 min"],
      ["Oct 2026", "100.0 kWh", "€30.00", "€25.00", "−€5.00", "€30.00Normaal and dal"],
      ["Total", "150.0 kWh", "€45.00", "€42.50", "−€2.50", "€47.50"],
    ]);
  });

  it("makes clear which strategy is the current one", async () => {
    mockFetch({ "GET /analysis/strategy-costs": json(analysis) });

    renderWithProviders(<Analysis />);

    expect(await screen.findByText("Current pricing strategy:")).toBeInTheDocument();
    const banner = screen.getByText("Current pricing strategy:").closest(".ant-flex") as HTMLElement;
    expect(banner).toHaveTextContent("Day ahead 15 min");
    // The column of the current strategy is marked, the other is not.
    const headers = within(screen.getByRole("table")).getAllByRole("columnheader").map((header) => header.textContent);
    expect(headers).toEqual(["Month", "Energy", "Normaal and dal", "Day ahead 15 minCurrent", "Difference", "Billed"]);
  });

  it("marks the normaal and dal column when that is the current strategy", async () => {
    mockFetch({ "GET /analysis/strategy-costs": json({ ...analysis, current_strategy: "normaal_dal" }) });

    renderWithProviders(<Analysis />);

    await screen.findByText("Month by month");
    const headers = within(screen.getByRole("table")).getAllByRole("columnheader").map((header) => header.textContent);
    expect(headers).toEqual(["Month", "Energy", "Normaal and dalCurrent", "Day ahead 15 min", "Difference", "Billed"]);
  });

  it("shows the energy, the actual cost, the cost with the other price type and the difference", async () => {
    mockFetch({ "GET /analysis/strategy-costs": json(analysis) });

    renderWithProviders(<Analysis />);

    expect(await tile("Energy charged")).toHaveTextContent("150.0 kWh");
    expect(await tile("Actually billed")).toHaveTextContent("€47.50");
    expect(await tile("With normaal and dal")).toHaveTextContent("€45.00");
    expect(await tile("Extra cost of the current billing")).toHaveTextContent("€2.50");
  });

  it("says what the current billing saved when the other price type would have cost more", async () => {
    mockFetch({
      "GET /analysis/strategy-costs": json({
        ...analysis,
        months: [month(2026, 10, "October", { energy_kwh: 10, normaal_dal_cost: 4, day_ahead_cost: 3, billed_cost: 3, billed_strategy: "day_ahead_15min" })],
      }),
    });

    renderWithProviders(<Analysis />);

    expect(await tile("Saved by the current billing")).toHaveTextContent("€1.00");
    expect(screen.getByText(/so the current way of billing/)).toHaveTextContent(
      "Actually billed €3.00. With normaal and dal it would have been €4.00, so the current way of billing saved €1.00 (25%).",
    );
  });

  it("puts the actual cost and the cost with the other price type of the past 12 months in the pie", async () => {
    mockFetch({ "GET /analysis/strategy-costs": json(analysis) });

    renderWithProviders(<Analysis />);

    expect(await screen.findByText("Actual cost versus the other price type, past 12 months")).toBeInTheDocument();
    expect(screen.getByTestId("cost-pie")).toHaveTextContent("Actual (Day ahead 15 min)=47.5,With Normaal and dal=45");
    expect(screen.getByText(/so the current way of billing/)).toHaveTextContent(
      "Actually billed €47.50. With normaal and dal it would have been €45.00, so the current way of billing cost €2.50 more (6%).",
    );
    expect(screen.getByText(/The past 12 months \(Oct 2026 to Dec 2026\)/)).toBeInTheDocument();
  });

  it("compares with day ahead when normaal and dal is the current strategy", async () => {
    mockFetch({ "GET /analysis/strategy-costs": json({ ...analysis, current_strategy: "normaal_dal" }) });

    renderWithProviders(<Analysis />);

    expect(await screen.findByTestId("cost-pie")).toHaveTextContent("Actual (Normaal and dal)=47.5,With Day ahead 15 min=42.5");
    expect(await tile("With day ahead 15 min")).toHaveTextContent("€42.50");
  });
  it("warns about months where the market price is only partly known", async () => {
    mockFetch({ "GET /analysis/strategy-costs": json(analysis) });

    renderWithProviders(<Analysis />);

    expect(await screen.findByText("The market price is missing for 17% of the energy")).toBeInTheDocument();
    expect(screen.getByText(/day-ahead cost of Nov 2026 is less reliable/)).toBeInTheDocument();
    // Only the incomplete month has the marker in its row.
    expect(screen.getAllByLabelText("Incomplete market prices")).toHaveLength(1);
  });

  it("does not warn when every month has its market prices", async () => {
    mockFetch({
      "GET /analysis/strategy-costs": json({
        ...analysis,
        months: analysis.months.map((entry) => ({ ...entry, day_ahead_coverage: 1 })),
      }),
    });

    renderWithProviders(<Analysis />);

    await screen.findByText("Month by month");
    expect(screen.queryByText(/The market price is missing/)).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Incomplete market prices")).not.toBeInTheDocument();
  });

  it("explains that no day-ahead prices are stored yet", async () => {
    mockFetch({
      "GET /analysis/strategy-costs": json({ ...analysis, day_ahead_prices_from: null, day_ahead_prices_until: null }),
    });

    renderWithProviders(<Analysis />);

    expect(await screen.findByText("No day-ahead prices are stored yet")).toBeInTheDocument();
  });

  it("explains that there are no charges yet", async () => {
    mockFetch({ "GET /analysis/strategy-costs": json({ ...analysis, charges_from: null, months: [] }) });

    renderWithProviders(<Analysis />);

    expect(await screen.findByText("No charges to analyse yet")).toBeInTheDocument();
  });

  it("tells the user when the analysis cannot be loaded", async () => {
    mockFetch({ "GET /analysis/strategy-costs": json({}, 500) });

    renderWithProviders(<Analysis />);

    expect(await screen.findByText("Failed to load the analysis.")).toBeInTheDocument();
    expect(screen.getByText("No charges to analyse yet")).toBeInTheDocument();
  });
});
