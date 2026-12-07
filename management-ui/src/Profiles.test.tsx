import { screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import Profiles from "./Profiles";
import { json, mockFetch } from "./test/mockFetch";
import { renderWithProviders } from "./test/render";

const profile = (id: number, name: string, summary: string, extra: Record<string, unknown> = {}) => ({
  id, name, summary, profile_type: "power_schedule", status: "Active", is_default: false, unavailable_reason: null, periods: [], ...extra,
});

const profiles = [
  profile(1, "standard", "11 kW, no charging between 16:00 and 22:00", { is_default: true }),
  profile(2, "boost", "22 kW"),
  profile(3, "sunshine", "up to 22 kW, following the strength of the sun", {
    profile_type: "sunshine", unavailable_reason: "Set the location in Settings first",
  }),
];

beforeEach(() => {
  vi.spyOn(console, "error").mockImplementation(() => {});
});

describe("Profiles", () => {
  it("shows what each profile does", async () => {
    mockFetch({ "GET /charging-profiles/": json(profiles) });

    renderWithProviders(<Profiles />);

    const standard = (await screen.findByText("standard")).closest("tr") as HTMLElement;
    expect(within(standard).getByText("11 kW, no charging between 16:00 and 22:00")).toBeInTheDocument();
    expect(within(standard).getByText("Default")).toBeInTheDocument();
    const boost = screen.getByText("boost").closest("tr") as HTMLElement;
    expect(within(boost).getByText("22 kW")).toBeInTheDocument();
    expect(within(boost).queryByText("Default")).not.toBeInTheDocument();
    expect(screen.getByText("up to 22 kW, following the strength of the sun")).toBeInTheDocument();
  });

  it("tells when residents can choose a profile and why they cannot", async () => {
    mockFetch({ "GET /charging-profiles/": json(profiles) });

    renderWithProviders(<Profiles />);

    const boost = (await screen.findByText("boost")).closest("tr") as HTMLElement;
    expect(within(boost).getByText("Yes")).toBeInTheDocument();
    const sunshine = screen.getByText("sunshine").closest("tr") as HTMLElement;
    expect(within(sunshine).getByText("Set the location in Settings first")).toBeInTheDocument();
  });

  it("cannot be used to add, change or remove a profile", async () => {
    mockFetch({ "GET /charging-profiles/": json(profiles) });

    renderWithProviders(<Profiles />);
    await screen.findByText("standard");

    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });

  it("tells the user when the profiles cannot be loaded", async () => {
    mockFetch({ "GET /charging-profiles/": json({}, 500) });

    renderWithProviders(<Profiles />);

    expect(await screen.findByText("Failed to load profiles")).toBeInTheDocument();
  });
});
