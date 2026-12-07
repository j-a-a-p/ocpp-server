import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import SunshineLocationCard from "./components/SunshineLocationCard";
import { json, mockFetch } from "./test/mockFetch";
import { renderWithProviders } from "./test/render";

interface TestSettings {
  petrol_price_eur_liter: number;
  latitude: number | null;
  longitude: number | null;
  updated_at: string;
}

const noLocation: TestSettings = { petrol_price_eur_liter: 2, latitude: null, longitude: null, updated_at: "2026-11-01T08:00:00" };
const amsterdam: TestSettings = { ...noLocation, latitude: 52.37, longitude: 4.89 };

const stack = (settings: TestSettings) =>
  mockFetch({
    "GET /settings/": json(settings),
    "PUT /settings/": (_url, init) => json({ ...settings, ...JSON.parse(String(init?.body)) }),
  });

const puts = (fetchMock: ReturnType<typeof stack>) =>
  fetchMock.mock.calls.filter(([, init]) => init?.method === "PUT").map(([, init]) => JSON.parse(String(init?.body)));

beforeEach(() => {
  vi.spyOn(console, "error").mockImplementation(() => {});
});

describe("SunshineLocationCard", () => {
  it("is empty until the location is set", async () => {
    stack(noLocation);

    renderWithProviders(<SunshineLocationCard />);

    expect(await screen.findByLabelText("Latitude")).toHaveValue("");
    expect(screen.getByLabelText("Longitude")).toHaveValue("");
    expect(screen.queryByRole("button", { name: "Remove location" })).not.toBeInTheDocument();
  });

  it("shows the location of the settings", async () => {
    stack(amsterdam);

    renderWithProviders(<SunshineLocationCard />);

    expect(await screen.findByLabelText("Latitude")).toHaveValue("52.3700");
    expect(screen.getByLabelText("Longitude")).toHaveValue("4.8900");
  });

  it("saves the location, and only the location", async () => {
    const fetchMock = stack(noLocation);
    renderWithProviders(<SunshineLocationCard />);

    await userEvent.type(await screen.findByLabelText("Latitude"), "52.37");
    await userEvent.type(screen.getByLabelText("Longitude"), "4.89");
    await userEvent.click(screen.getByRole("button", { name: "Save location" }));

    expect(await screen.findByText("Location saved")).toBeInTheDocument();
    expect(puts(fetchMock)).toEqual([{ latitude: 52.37, longitude: 4.89 }]);
    expect(screen.getByRole("button", { name: "Remove location" })).toBeInTheDocument();
  });

  it("does not save without both numbers", async () => {
    const fetchMock = stack(noLocation);
    renderWithProviders(<SunshineLocationCard />);

    await userEvent.type(await screen.findByLabelText("Latitude"), "52.37");
    await userEvent.click(screen.getByRole("button", { name: "Save location" }));

    expect(await screen.findByText("Please enter the longitude")).toBeInTheDocument();
    expect(puts(fetchMock)).toEqual([]);
  });

  it("removes the location", async () => {
    const fetchMock = stack(amsterdam);
    renderWithProviders(<SunshineLocationCard />);

    await userEvent.click(await screen.findByRole("button", { name: "Remove location" }));

    expect(await screen.findByText("Location removed")).toBeInTheDocument();
    expect(puts(fetchMock)).toEqual([{ latitude: null, longitude: null }]);
    expect(screen.getByLabelText("Latitude")).toHaveValue("");
    expect(screen.queryByRole("button", { name: "Remove location" })).not.toBeInTheDocument();
  });

  it("shows the reason when saving is refused", async () => {
    mockFetch({ "GET /settings/": json(noLocation), "PUT /settings/": json({ detail: "Not allowed" }, 403) });
    renderWithProviders(<SunshineLocationCard />);

    await userEvent.type(await screen.findByLabelText("Latitude"), "52.37");
    await userEvent.type(screen.getByLabelText("Longitude"), "4.89");
    await userEvent.click(screen.getByRole("button", { name: "Save location" }));

    expect(await screen.findByText("Not allowed")).toBeInTheDocument();
  });
});
