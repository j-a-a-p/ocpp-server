import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import PetrolPriceCard from "./components/PetrolPriceCard";
import { json, mockFetch } from "./test/mockFetch";
import { renderWithProviders } from "./test/render";

const settings = { petrol_price_eur_liter: 2, latitude: null, longitude: null, updated_at: "2026-11-01T08:00:00" };

beforeEach(() => {
  vi.spyOn(console, "error").mockImplementation(() => {});
});

describe("PetrolPriceCard", () => {
  it("shows the petrol price of the settings", async () => {
    mockFetch({ "GET /settings/": json(settings) });

    renderWithProviders(<PetrolPriceCard />);

    expect(await screen.findByLabelText("Petrol price per liter")).toHaveValue("2.00");
  });

  it("saves a new petrol price", async () => {
    const fetchMock = mockFetch({
      "GET /settings/": json(settings),
      "PUT /settings/": (_url, init) => json({ ...settings, ...JSON.parse(String(init?.body)) }),
    });
    renderWithProviders(<PetrolPriceCard />);
    const input = await screen.findByLabelText("Petrol price per liter");

    await userEvent.clear(input);
    await userEvent.type(input, "2.15");
    await userEvent.click(screen.getByRole("button", { name: "Save petrol price" }));

    expect(await screen.findByText("Petrol price saved")).toBeInTheDocument();
    const put = fetchMock.mock.calls.find(([, init]) => init?.method === "PUT")!;
    expect(JSON.parse(String(put[1]?.body))).toEqual({ petrol_price_eur_liter: 2.15 });
  });

  it("does not save a petrol price of zero", async () => {
    const fetchMock = mockFetch({ "GET /settings/": json(settings) });
    renderWithProviders(<PetrolPriceCard />);
    const input = await screen.findByLabelText("Petrol price per liter");

    await userEvent.clear(input);
    await userEvent.type(input, "0");
    await userEvent.click(screen.getByRole("button", { name: "Save petrol price" }));

    expect(await screen.findByText("Price must be positive")).toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([, init]) => init?.method === "PUT")).toBe(false);
  });

  it("shows the reason when saving is refused", async () => {
    mockFetch({ "GET /settings/": json(settings), "PUT /settings/": json({ detail: "Not allowed" }, 403) });
    renderWithProviders(<PetrolPriceCard />);
    await screen.findByLabelText("Petrol price per liter");

    await userEvent.click(screen.getByRole("button", { name: "Save petrol price" }));

    expect(await screen.findByText("Not allowed")).toBeInTheDocument();
  });
});
