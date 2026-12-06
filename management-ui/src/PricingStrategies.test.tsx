import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import PricingStrategiesCard from "./components/PricingStrategiesCard";
import { json, mockFetch } from "./test/mockFetch";
import { renderWithProviders } from "./test/render";

const strategy = (code: string, enabled: boolean, in_use: boolean) => ({ code, enabled, in_use, updated_at: "2026-11-01T08:00:00" });

const strategies = [strategy("normaal_dal", true, true), strategy("day_ahead_15min", true, false)];

beforeEach(() => {
  vi.spyOn(console, "error").mockImplementation(() => {});
});

describe("PricingStrategiesCard", () => {
  it("lists the strategies with their state and marks the one in use", async () => {
    mockFetch({ "GET /pricing-strategies/": json(strategies) });

    renderWithProviders(<PricingStrategiesCard />);

    expect(await screen.findByText("Normaal and dal")).toBeInTheDocument();
    expect(screen.getByText("Day ahead 15 min")).toBeInTheDocument();
    expect(screen.getByText("In use")).toBeInTheDocument();
    expect(screen.getByRole("switch", { name: "Normaal and dal active" })).toBeChecked();
    expect(screen.getByRole("switch", { name: "Day ahead 15 min active" })).toBeChecked();
  });

  it("cannot switch off the strategy that is in use", async () => {
    mockFetch({ "GET /pricing-strategies/": json(strategies) });

    renderWithProviders(<PricingStrategiesCard />);

    expect(await screen.findByRole("switch", { name: "Normaal and dal active" })).toBeDisabled();
    expect(screen.getByRole("switch", { name: "Day ahead 15 min active" })).toBeEnabled();
  });

  it("deactivates a strategy and tells the page which ones are off", async () => {
    const onChange = vi.fn();
    const fetchMock = mockFetch({
      "GET /pricing-strategies/": json(strategies),
      "PUT /pricing-strategies/day_ahead_15min": json(strategy("day_ahead_15min", false, false)),
    });
    renderWithProviders(<PricingStrategiesCard onChange={onChange} />);

    await userEvent.click(await screen.findByRole("switch", { name: "Day ahead 15 min active" }));

    expect(await screen.findByText("Day ahead 15 min deactivated")).toBeInTheDocument();
    const put = fetchMock.mock.calls.find(([, init]) => init?.method === "PUT")!;
    expect(JSON.parse(String(put[1]?.body))).toEqual({ enabled: false });
    expect(screen.getByRole("switch", { name: "Day ahead 15 min active" })).not.toBeChecked();
    expect(onChange).toHaveBeenLastCalledWith([strategies[0], strategy("day_ahead_15min", false, false)]);
  });

  it("activates a strategy that is off", async () => {
    mockFetch({
      "GET /pricing-strategies/": json([strategies[0], strategy("day_ahead_15min", false, false)]),
      "PUT /pricing-strategies/day_ahead_15min": json(strategy("day_ahead_15min", true, false)),
    });
    renderWithProviders(<PricingStrategiesCard />);

    await userEvent.click(await screen.findByRole("switch", { name: "Day ahead 15 min active" }));

    expect(await screen.findByText("Day ahead 15 min activated")).toBeInTheDocument();
    expect(screen.getByRole("switch", { name: "Day ahead 15 min active" })).toBeChecked();
  });

  it("shows the reason when the server refuses the change and keeps the switch as it was", async () => {
    mockFetch({
      "GET /pricing-strategies/": json(strategies),
      "PUT /pricing-strategies/day_ahead_15min": json({ detail: "This pricing strategy is in use." }, 409),
    });
    renderWithProviders(<PricingStrategiesCard />);

    await userEvent.click(await screen.findByRole("switch", { name: "Day ahead 15 min active" }));

    expect(await screen.findByText("This pricing strategy is in use.")).toBeInTheDocument();
    expect(screen.getByRole("switch", { name: "Day ahead 15 min active" })).toBeChecked();
  });

  it("tells the user when the strategies cannot be loaded", async () => {
    mockFetch({ "GET /pricing-strategies/": json({}, 500) });

    renderWithProviders(<PricingStrategiesCard />);

    expect(await screen.findByText("Failed to load the pricing strategies.")).toBeInTheDocument();
  });
});
