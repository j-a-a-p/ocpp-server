import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import { json, mockFetch } from "./test/mockFetch";
import { ThemeProvider } from "./theme/ThemeProvider";

const signedIn = {
  resident_id: 1, email: "anna@example.com", full_name: "Anna", status: "active", roles: ["resident"],
  household_id: 1, is_main_member: false, household_head_id: 2,
  residency_start_date: "2026-01-01", residency_end_date: null, residency_state: "active",
  location_id: 1,
  location: {
    id: 1, label: "Hoofdstraat 12", street_name: "Hoofdstraat", house_number: "12",
    house_number_suffix: null, zip_code: null, city: null, description: null,
  },
};

const devices = [
  { id: 2, device_name: "Chrome on Windows", created: "2026-12-06T09:00:00", last_used_at: "2026-12-06T10:30:00", is_current: true },
];

const stack = (validate: Response) =>
  mockFetch({
    "GET /auth/validate": validate,
    "GET /auth/sessions": json(devices),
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
  });

const open = (path: string) => {
  window.history.pushState({}, "", `/resident-ui${path}`);
  return render(
    <ThemeProvider>
      <App />
    </ThemeProvider>
  );
};

beforeEach(() => {
  vi.spyOn(console, "error").mockImplementation(() => {});
});

describe("resident App", () => {
  it("opens the devices settings from the address", async () => {
    stack(json(signedIn));

    open("/settings");

    expect(window.location.pathname).toBe("/resident-ui/settings");
    expect(await screen.findByRole("cell", { name: /Chrome on Windows/ })).toBeInTheDocument();
    expect(screen.getByText("This device")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Home" })).toBeInTheDocument();
  });

  it("opens settings from the header and goes back home", async () => {
    stack(json(signedIn));
    open("/");
    expect(await screen.findByText("Resident portal")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Settings" }));

    expect(await screen.findByRole("cell", { name: /Chrome on Windows/ })).toBeInTheDocument();
    expect(window.location.pathname).toBe("/resident-ui/settings");

    await userEvent.click(screen.getByRole("link", { name: "Home" }));

    expect(await screen.findByText("Resident portal")).toBeInTheDocument();
    expect(window.location.pathname).toMatch(/^\/resident-ui\/?$/);
  });
});
