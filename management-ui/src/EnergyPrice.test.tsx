import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import EnergyPriceCard from "./components/EnergyPriceCard";
import { json, mockFetch, requests } from "./test/mockFetch";
import { renderWithProviders } from "./test/render";

const energyPrice = {
  price_type: "normaal_dal",
  energy_target_kwh: 0,
  deadline_time: "07:00",
  markup_eur_kwh: 0,
  energy_tax_eur_kwh: 0,
  vat_percent: 21,
  updated_at: "2026-11-01T08:00:00",
  max_power_kw: null,
};

beforeEach(() => {
  vi.spyOn(console, "error").mockImplementation(() => {});
});

describe("EnergyPriceCard", () => {
  it("shows the pricing strategy in use today and says when no station has reported its maximum power", async () => {
    mockFetch({ "GET /energy-price": json(energyPrice) });

    renderWithProviders(<EnergyPriceCard />);

    expect(await screen.findByText("Pricing strategy in use today: Normaal and dal")).toBeInTheDocument();
    expect(screen.getByText("Maximum charging power: not reported by a station yet")).toBeInTheDocument();
  });

  it("shows the maximum power that the station reported, read only", async () => {
    mockFetch({ "GET /energy-price": json({ ...energyPrice, max_power_kw: 7.36 }) });

    renderWithProviders(<EnergyPriceCard />);

    expect(await screen.findByText("Maximum charging power: 7.36 kW (reported by the station)")).toBeInTheDocument();
  });

  it("has no grid fee and no fixed costs", async () => {
    mockFetch({ "GET /energy-price": json(energyPrice) });

    renderWithProviders(<EnergyPriceCard />);
    await screen.findByText("Pricing strategy in use today: Normaal and dal");

    expect(screen.queryByLabelText("Supplier margin")).not.toBeInTheDocument();
    expect(screen.queryByText(/\+ supplier margin/)).not.toBeInTheDocument();
    expect(screen.getByLabelText("Energy tax")).toBeInTheDocument();
    expect(screen.getByLabelText("VAT")).toBeInTheDocument();
    expect(screen.queryByLabelText("Grid fee")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Fixed costs")).not.toBeInTheDocument();
  });

  it("shows the day ahead strategy when that is the one in use today", async () => {
    mockFetch({ "GET /energy-price": json({ ...energyPrice, price_type: "day_ahead_15min" }) });

    renderWithProviders(<EnergyPriceCard />);

    expect(await screen.findByText("Pricing strategy in use today: Day ahead 15 min")).toBeInTheDocument();
    expect(screen.getByLabelText("Supplier margin")).toBeInTheDocument();
    expect(screen.getByText("+ supplier margin: €0.0000")).toBeInTheDocument();
  });

  it("does not choose the pricing strategy: that is scheduled per day", async () => {
    mockFetch({ "GET /energy-price": json(energyPrice) });
    renderWithProviders(<EnergyPriceCard />);
    await screen.findByText("Pricing strategy in use today: Normaal and dal");

    expect(screen.queryByRole("radio")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Price type")).not.toBeInTheDocument();
  });

  it("always asks for the energy and the deadline of the day ahead plan", async () => {
    mockFetch({ "GET /energy-price": json(energyPrice) });
    renderWithProviders(<EnergyPriceCard />);
    await screen.findByText("Pricing strategy in use today: Normaal and dal");

    expect(screen.getByText("Energy ready by the deadline")).toBeInTheDocument();
    expect(screen.getByText("Deadline")).toBeInTheDocument();
  });

  it("splits what a kWh really costs into net price, energy tax and VAT, as the user types", async () => {
    mockFetch({ "GET /energy-price": json({ ...energyPrice, price_type: "day_ahead_15min" }) });
    renderWithProviders(<EnergyPriceCard />);

    // 150 EUR/MWh with nothing on top: 0.15 EUR/kWh net plus 21% VAT.
    expect(await screen.findByText("Price you pay: €0.1815 / kWh")).toBeInTheDocument();
    expect(screen.getByText("Net price: €0.1500")).toBeInTheDocument();

    const margin = screen.getByLabelText("Supplier margin");
    await userEvent.clear(margin);
    await userEvent.type(margin, "0.02");
    await userEvent.tab();

    // The margin is part of the net price: 0.15 + 0.02, then * 1.21.
    await waitFor(() => expect(screen.getByText("Price you pay: €0.2057 / kWh")).toBeInTheDocument());
    expect(screen.getByText("+ supplier margin: €0.0200")).toBeInTheDocument();
    expect(screen.getByText("Net price: €0.1700")).toBeInTheDocument();

    const tax = screen.getByLabelText("Energy tax");
    await userEvent.clear(tax);
    await userEvent.type(tax, "0.1");
    await userEvent.tab();

    // (0.17 + 0.10) * 1.21 = 0.3267, of which 0.0567 is VAT.
    await waitFor(() => expect(screen.getByText("Price you pay: €0.3267 / kWh")).toBeInTheDocument());
    expect(screen.getByText("+ energy tax: €0.1000")).toBeInTheDocument();
    expect(screen.getByText("+ VAT 21%: €0.0567")).toBeInTheDocument();
    expect(screen.getByText("Net price: €0.1700")).toBeInTheDocument();
  });

  it("saves the margin, the energy tax, the deadline as HH:MM and the VAT", async () => {
    const fetchMock = mockFetch({
      "GET /energy-price": json({ ...energyPrice, markup_eur_kwh: 0.02, energy_tax_eur_kwh: 0.1 }),
      "PUT /energy-price": json({ ...energyPrice, markup_eur_kwh: 0.02, energy_tax_eur_kwh: 0.1, updated_at: "2026-11-29T15:00:00" }),
    });
    renderWithProviders(<EnergyPriceCard />);
    await screen.findByText("Pricing strategy in use today: Normaal and dal");
    expect(screen.queryByLabelText("Supplier margin")).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Save energy price" }));

    expect(await screen.findByText("Energy price saved")).toBeInTheDocument();
    const put = fetchMock.mock.calls.find(([, init]) => init?.method === "PUT")!;
    // The pricing strategy is not part of it: it is scheduled per day.
    expect(JSON.parse(String(put[1]?.body))).toEqual({
      energy_target_kwh: 0,
      deadline_time: "07:00",
      markup_eur_kwh: 0.02,
      energy_tax_eur_kwh: 0.1,
      vat_percent: 21,
    });
    expect(requests(fetchMock).filter((request) => request.startsWith("PUT"))).toHaveLength(1);
  });

  it("shows the reason when the server refuses the energy price", async () => {
    mockFetch({
      "GET /energy-price": json(energyPrice),
      "PUT /energy-price": json({ detail: "deadline_time must be a time of day as HH:MM" }, 422),
    });
    renderWithProviders(<EnergyPriceCard />);
    await screen.findByText("Pricing strategy in use today: Normaal and dal");

    await userEvent.click(screen.getByRole("button", { name: "Save energy price" }));

    expect(await screen.findByText("deadline_time must be a time of day as HH:MM")).toBeInTheDocument();
  });

  it("tells the user when the energy price cannot be loaded", async () => {
    mockFetch({ "GET /energy-price": json({}, 500) });

    renderWithProviders(<EnergyPriceCard />);

    expect(await screen.findByText("Failed to load the energy price.")).toBeInTheDocument();
  });
});
