import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import Home from "./Home";
import { useAuth } from "./contexts/AuthContext";
import { json, mockFetch, requests } from "./test/mockFetch";
import { renderWithProviders } from "./test/render";
import type { AuthUser } from "./utils/auth";

const log = (id: number, energy_kwh: number, delta_power_cost: number) => ({
  id, charge_transaction_id: 1, power_kw: 7, energy_kwh, created: "2026-11-15T10:30:00", delta_power_cost, kwh_rate: 0.3,
});

// Newest first, like the API. Two sessions in November, one in October.
const charges = [
  { id: 3, station_id: "CP2", rfid: "04AABBCC", card_name: "Tesla", created: "2026-11-20T09:00:00", final_energy_kwh: 4, power_logs: [log(5, 4, 1.2)] },
  { id: 2, station_id: "CP1", rfid: "04AABBCC", card_name: "Tesla", created: "2026-11-15T10:30:00", final_energy_kwh: 12.5, power_logs: [log(3, 5, 1.5), log(4, 12.5, 2.25)] },
  { id: 1, station_id: "CP1", rfid: "04DDEEFF", card_name: "Visitor", created: "2026-10-02T09:00:00", final_energy_kwh: 3, power_logs: [log(1, 3, 0.9)] },
];

const myCards = [
  { rfid: "04AABBCC", name: "Tesla", resident_id: 1 },
  { rfid: "04DDEEFF", name: "Visitor", resident_id: 1 },
];

const refused = { id: 9, rfid: "DEADBEEF", station_id: "CP1", created: "2026-11-22T08:00:00" };

const chargingProfiles = {
  selected_id: 1,
  profiles: [
    { id: 1, name: "standard", summary: "11 kW, no charging between 16:00 and 22:00" },
    { id: 2, name: "boost", summary: "22 kW" },
  ],
};

const stack = (extra: Parameters<typeof mockFetch>[0] = {}) =>
  mockFetch({
    "GET /charge-transactions/my-transactions": json(charges),
    "GET /cards/my_cards": json({ cards: myCards }),
    "GET /cards/refused": json({ detail: "No refused cards found" }, 404),
    "GET /settings/": json({ petrol_price_eur_liter: 2, updated_at: "2026-12-06T10:00:00" }),
    "GET /charging-now": json({ charging: false, price_type: "normaal_dal", rate_eur_kwh: 0.3, tariff: "dal" }),
    "GET /charging-profiles/mine": json(chargingProfiles),
    ...extra,
  });

vi.mock("./contexts/AuthContext", () => ({ useAuth: vi.fn() }));

// The chart needs a canvas, which jsdom does not have. Show the values the page passes to it instead.
vi.mock("@ant-design/charts", () => ({
  Column: ({ data }: { data: { month: string; year: string; energy: number }[] }) => (
    <div data-testid="yearly-chart">{data.filter((point) => point.energy > 0).map((point) => `${point.month} ${point.year}: ${point.energy}`).join(", ")}</div>
  ),
  Line: () => <div data-testid="line" />,
}));

const logout = vi.fn(async () => {});

const resident: AuthUser = {
  resident_id: 1, email: "anna@example.com", full_name: "Anna", roles: ["resident"], household_head_id: null,
  location_id: 1, location: { id: 1, label: "Hoofdstraat 12 A", street_name: "Hoofdstraat", house_number: "12", house_number_suffix: "A", zip_code: "3511 AB", city: "Utrecht", description: null },
};

const signedInAs = (user: AuthUser | null) =>
  vi.mocked(useAuth).mockReturnValue({ isAuthenticated: true, isLoading: false, serverAvailable: true, user, checkAuth: async () => {}, logout });

beforeEach(() => {
  vi.spyOn(console, "error").mockImplementation(() => {});
  logout.mockClear();
  signedInAs(resident);
});

describe("Home (the resident portal)", () => {
  it("shows the totals of all sessions", async () => {
    stack();

    renderWithProviders(<Home />);

    expect(await screen.findByText(/You paid €5\.85 for charging/)).toBeInTheDocument();
    expect(screen.queryByText("Total energy")).not.toBeInTheDocument();
    expect(screen.queryByText("Total cost")).not.toBeInTheDocument();
    expect(screen.getByText("Resident portal")).toBeInTheDocument();
  });

  it("shows the charging profile and lets the resident pick another", async () => {
    const fetchMock = stack({
      "PUT /charging-profiles/mine": json({ ...chargingProfiles, selected_id: 2 }),
    });

    renderWithProviders(<Home />);

    expect(await screen.findByRole("group", { name: "Charging profile, currently Standard" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Standard" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: "Standard" })).toHaveAttribute("title", "11 kW, no charging between 16:00 and 22:00");
    expect(screen.getByRole("button", { name: "Boost" })).toHaveAttribute("aria-pressed", "false");

    await userEvent.click(screen.getByRole("button", { name: "Boost" }));

    expect(await screen.findByRole("group", { name: "Charging profile, currently Boost" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Boost" })).toHaveAttribute("aria-pressed", "true");
    const saved = requests(fetchMock).find((request) => request.startsWith("PUT"));
    expect(saved).toEqual(expect.stringMatching(/\/charging-profiles\/mine$/));
    const body = fetchMock.mock.calls.find(([, init]) => (init?.method ?? "GET").toUpperCase() === "PUT")?.[1]?.body;
    expect(JSON.parse(String(body))).toEqual({ profile_id: 2 });
  });

  describe("welcome", () => {
    it("welcomes the resident, says they are not charging and gives the rate and the petrol comparison", async () => {
      stack();

      renderWithProviders(<Home />);

      const welcome = (await screen.findByText("Welcome Anna")).closest(".ant-card") as HTMLElement;
      expect(welcome).toHaveTextContent("You are currently not charging.");
      expect(welcome).toHaveTextContent("The charge rate now is €0.3000 per kWh (dal).");
      expect(welcome).toHaveTextContent("You paid €5.85 for charging. The same energy in a petrol car would have cost €14.35, so you saved €8.50");
      const metrics = screen.getByText("CO₂ saved");
      expect(welcome.compareDocumentPosition(metrics) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    });

    it("says the resident is charging and names the day-ahead rate", async () => {
      stack({ "GET /charging-now": json({ charging: true, price_type: "day_ahead_15min", rate_eur_kwh: 0.3267, tariff: null }) });

      renderWithProviders(<Home />);

      const welcome = (await screen.findByText("Welcome Anna")).closest(".ant-card") as HTMLElement;
      expect(welcome).toHaveTextContent("You are currently charging.");
      expect(welcome).toHaveTextContent("The charge rate now is €0.3267 per kWh (day ahead).");
    });

    it("says the rate is not known yet when there is no price", async () => {
      stack({ "GET /charging-now": json({ charging: false, price_type: "day_ahead_15min", rate_eur_kwh: null, tariff: null }) });

      renderWithProviders(<Home />);

      expect(await screen.findByText(/The charge rate now is not known yet/)).toBeInTheDocument();
    });

    it("leaves the petrol comparison out of the welcome when the petrol price cannot be loaded", async () => {
      stack({ "GET /settings/": json({ detail: "nope" }, 500) });

      renderWithProviders(<Home />);

      expect(await screen.findByText("Welcome Anna")).toBeInTheDocument();
      await screen.findByText("CO₂ saved");
      expect(screen.queryByText(/petrol car/)).not.toBeInTheDocument();
    });
  });

  describe("feel good metrics", () => {
    it("shows what charging green saved", async () => {
      stack();

      renderWithProviders(<Home />);

      // 19.5 kWh: 16.6 kg CO2, 0.8 tree-years, 7.2 liters of petrol
      expect(await screen.findByText("16.6")).toBeInTheDocument();
      expect(screen.getByText("0.8")).toBeInTheDocument();
      expect(screen.getByText("7.2")).toBeInTheDocument();
      const impact = screen.getByText("CO₂ saved");
      const charging = screen.getByText("Charging sessions", { selector: ".ant-statistic-title" });
      expect(impact.closest(".ant-row")).toContainElement(charging);
      expect(charging.closest(".ant-statistic")).toHaveTextContent("3");
    });

    it("writes the petrol comparison into the welcome at the petrol price from the settings", async () => {
      stack({ "GET /settings/": json({ petrol_price_eur_liter: 2.5, updated_at: "2026-12-06T10:00:00" }) });

      renderWithProviders(<Home />);

      const welcome = (await screen.findByText("Welcome Anna")).closest(".ant-card") as HTMLElement;
      // 7.175 liters at 2.50
      expect(welcome).toHaveTextContent("would have cost €17.94, so you saved €12.09.");
      expect(welcome).not.toHaveTextContent("per liter");
      expect(screen.queryByText("Your charging costs vs. petrol")).not.toBeInTheDocument();
    });
  });

  describe("energy per month, year to year", () => {
    it("shows the months next to the same months of other years, as one row", async () => {
      stack({
        "GET /charge-transactions/my-transactions": json([
          ...charges,
          { id: 4, station_id: "CP1", rfid: "04AABBCC", card_name: "Tesla", created: "2025-11-10T09:00:00", final_energy_kwh: 8, power_logs: [] },
        ]),
      });

      renderWithProviders(<Home />);

      const chart = await screen.findByTestId("yearly-chart");
      expect(chart).toHaveTextContent("Nov 2025: 8, Oct 2026: 3, Nov 2026: 16.5");
      expect(chart.closest(".ant-col")).toHaveClass("ant-col-24");
    });

    it("says there is no usage yet without charges", async () => {
      stack({ "GET /charge-transactions/my-transactions": json([]) });

      renderWithProviders(<Home />);

      const card = (await screen.findByText("Energy per month, year to year")).closest(".ant-card") as HTMLElement;
      expect(await within(card).findByText("No usage yet")).toBeInTheDocument();
      expect(screen.queryByTestId("yearly-chart")).not.toBeInTheDocument();
    });
  });

  it("shows the usage per month, newest first", async () => {
    stack();

    renderWithProviders(<Home />);

    const november = await screen.findByText("November '26");
    const table = november.closest("table") as HTMLElement;
    const rows = within(table).getAllByRole("row").slice(1);
    expect(rows).toHaveLength(2);
    expect(within(rows[0]).getByText("November '26")).toBeInTheDocument();
    expect(within(rows[0]).getByText("16.5 kWh")).toBeInTheDocument();
    expect(within(rows[0]).getByText("€4.95")).toBeInTheDocument();
    expect(within(rows[1]).getByText("October '26")).toBeInTheDocument();
    expect(within(rows[1]).getByText("3.0 kWh")).toBeInTheDocument();
  });

  it("lists every session with the card, station, energy and cost", async () => {
    stack();

    renderWithProviders(<Home />);

    const station = await screen.findByText("CP2");
    const row = station.closest("tr") as HTMLElement;
    expect(within(row).getByText("Tesla")).toBeInTheDocument();
    expect(within(row).getByText("4.0 kWh")).toBeInTheDocument();
    expect(within(row).getByText("€1.20")).toBeInTheDocument();
  });

  it("offers a chart only for sessions with more than one power log", async () => {
    stack();

    renderWithProviders(<Home />);

    await screen.findByText("CP2");
    expect(screen.getAllByRole("button", { name: "Show chart" })).toHaveLength(1);
  });

  it("shows the cards of the resident", async () => {
    stack();

    renderWithProviders(<Home />);

    const heading = await screen.findByText("My cards");
    const card = heading.closest(".ant-card") as HTMLElement;
    expect(await within(card).findByText("04AABBCC")).toBeInTheDocument();
    expect(within(card).getByText("04DDEEFF")).toBeInTheDocument();
  });

  describe("adding a card that a charger refused", () => {
    it("asks on top of the page, as a warning, if it is a new card", async () => {
      stack({ "GET /cards/refused": json({ refused_cards: [refused] }) });

      renderWithProviders(<Home />);

      const question = await screen.findByText("Do you want to add a new card?");
      expect(question.closest(".ant-alert")).toHaveClass("ant-alert-warning");
      const first = screen.getAllByRole("alert")[0];
      expect(first).toContainElement(question);
      expect(screen.queryByText("Refused cards")).not.toBeInTheDocument();
    });

    it("asks nothing when no card was refused", async () => {
      stack();

      renderWithProviders(<Home />);

      await screen.findByText("My cards");
      expect(screen.queryByText("Do you want to add a new card?")).not.toBeInTheDocument();
    });

    it("adds the card on yes and then says to start charging within 10 minutes, with a countdown", async () => {
      let added = false;
      const expires = () => new Date(Date.now() + 10 * 60_000).toISOString();
      const fetchMock = stack({
        "GET /cards/refused": () => (added ? json({ detail: "none" }, 404) : json({ refused_cards: [refused] })),
        "GET /cards/my_cards": () =>
          json({ cards: added ? [...myCards, { rfid: "DEADBEEF", name: "DEADBEEF", resident_id: 1, onboarding_expires_at: expires() }] : myCards }),
        "POST /cards/add_card/CP1": () => {
          added = true;
          return json({ rfid: "DEADBEEF", name: "DEADBEEF", resident_id: 1, onboarding_expires_at: expires() });
        },
      });
      renderWithProviders(<Home />);

      await userEvent.click(await screen.findByRole("button", { name: /yes, add this card/i }));

      expect(await screen.findByText(/Start charging with your new card within/)).toBeInTheDocument();
      expect(screen.getByText(/10:00|9:5\d/)).toBeInTheDocument();
      expect(screen.getByText(/DEADBEEF is added to your account/)).toBeInTheDocument();
      expect(requests(fetchMock).filter((request) => request.startsWith("POST"))).toEqual([expect.stringMatching(/\/cards\/add_card\/CP1$/)]);
      await waitFor(() => expect(screen.queryByText("Do you want to add a new card?")).not.toBeInTheDocument());
      expect(requests(fetchMock).filter((request) => request.includes("/cards/my_cards"))).toHaveLength(2);
    });

    it("tells the resident when the card cannot be added", async () => {
      stack({
        "GET /cards/refused": json({ refused_cards: [refused] }),
        "POST /cards/add_card/CP1": json({ detail: "This card is already registered" }, 409),
      });
      renderWithProviders(<Home />);

      await userEvent.click(await screen.findByRole("button", { name: /yes, add this card/i }));

      expect(await screen.findByText("Failed to add card")).toBeInTheDocument();
      expect(screen.getByText("Do you want to add a new card?")).toBeInTheDocument();
    });
  });
  describe("household members", () => {
    const members = [{ id: 7, full_name: "Bob Brown", email: "bob@example.com", status: "invited", location_id: 1, location: null }];

    it("lists the household members of a resident", async () => {
      stack({ "GET /residents/household-members": json(members) });

      renderWithProviders(<Home />);

      const card = (await screen.findByText("Household members")).closest(".ant-card") as HTMLElement;
      expect(await within(card).findByText("Bob Brown")).toBeInTheDocument();
      expect(within(card).getByText("bob@example.com")).toBeInTheDocument();
      expect(within(card).getByText("Invited")).toBeInTheDocument();
    });

    it("invites a household member without asking for a location, which is the location of the resident", async () => {
      let list: typeof members = [];
      const fetchMock = stack({
        "GET /residents/household-members": () => json(list),
        "POST /residents/household-members": (_url, init) => {
          list = members;
          return json({ ...members[0], ...JSON.parse(String(init?.body)) });
        },
      });
      renderWithProviders(<Home />);

      await userEvent.click(await screen.findByRole("button", { name: /invite/i }));
      expect(screen.getByText("(Hoofdstraat 12 A)")).toBeInTheDocument();
      expect(screen.queryByLabelText("Street name")).not.toBeInTheDocument();
      await userEvent.type(screen.getByLabelText("Full name"), "Bob Brown");
      await userEvent.type(screen.getByLabelText("Email"), "bob@example.com");
      await userEvent.click(screen.getByRole("button", { name: /send invitation/i }));

      expect(await screen.findByText("Invitation sent")).toBeInTheDocument();
      expect(await screen.findByText("bob@example.com", { selector: ".ant-typography" })).toBeInTheDocument();
      const post = fetchMock.mock.calls.find(([, init]) => init?.method === "POST")!;
      expect(JSON.parse(String(post[1]?.body))).toEqual({ full_name: "Bob Brown", email: "bob@example.com" });
    });

    it("shows the reason when the invitation is refused and keeps the form open", async () => {
      stack({
        "GET /residents/household-members": json([]),
        "POST /residents/household-members": json({ detail: "Resident with this email already exists" }, 400),
      });
      renderWithProviders(<Home />);

      await userEvent.click(await screen.findByRole("button", { name: /invite/i }));
      await userEvent.type(screen.getByLabelText("Full name"), "Bob Brown");
      await userEvent.type(screen.getByLabelText("Email"), "bob@example.com");
      await userEvent.click(screen.getByRole("button", { name: /send invitation/i }));

      expect(await screen.findByText("Resident with this email already exists")).toBeInTheDocument();
      expect(screen.getByLabelText("Full name")).toHaveValue("Bob Brown");
    });

    it("cannot invite while the location of the resident is not known", async () => {
      signedInAs({ ...resident, location_id: null, location: null });
      stack({ "GET /residents/household-members": json([]) });

      renderWithProviders(<Home />);

      expect(await screen.findByText(/location is not known yet/i)).toBeInTheDocument();
      expect(screen.getByRole("button", { name: /invite/i })).toBeDisabled();
    });

    it("is not offered to a household member, who cannot invite anyone", async () => {
      signedInAs({ ...resident, household_head_id: 3 });
      const fetchMock = stack();

      renderWithProviders(<Home />);

      await screen.findByText("My cards");
      expect(screen.queryByText("Household members")).not.toBeInTheDocument();
      expect(requests(fetchMock).filter((request) => request.includes("household-members"))).toEqual([]);
    });
  });

  it("tells a manager who is not a resident that the account cannot charge, instead of showing the charging pages", async () => {
    signedInAs({ ...resident, roles: ["manager"] });
    const fetchMock = stack();

    renderWithProviders(<Home />);

    expect(await screen.findByText("Your account cannot charge")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "management portal" })).toHaveAttribute("href", "/management-ui/");
    expect(screen.queryByText("My cards")).not.toBeInTheDocument();
    expect(screen.queryByText("Station status")).not.toBeInTheDocument();
    expect(requests(fetchMock)).toEqual([]);
  });

  it("logs the resident out with the button in the header", async () => {
    stack();
    renderWithProviders(<Home />);

    await userEvent.click(screen.getByRole("button", { name: /log out/i }));

    expect(logout).toHaveBeenCalledOnce();
  });

  it("tells the resident when logging out fails", async () => {
    stack();
    logout.mockRejectedValueOnce(new Error("Logout failed: 500"));
    renderWithProviders(<Home />);

    await userEvent.click(screen.getByRole("button", { name: /log out/i }));

    expect(await screen.findByText("Failed to log out")).toBeInTheDocument();
  });

  it("tells the resident when the sessions cannot be loaded", async () => {
    stack({ "GET /charge-transactions/my-transactions": json({}, 500) });

    renderWithProviders(<Home />);

    expect(await screen.findByText("Failed to load your charging sessions")).toBeInTheDocument();
    expect(screen.getByText("No charging sessions yet")).toBeInTheDocument();
  });

  describe("residency lifecycle states", () => {
    it("shows a welcome landing page before the residency start date explaining the product and when charging starts", async () => {
      signedInAs({
        ...resident,
        is_main_member: true,
        residency_start_date: "2026-07-01",
        residency_end_date: null,
        residency_state: "upcoming",
      });
      const fetchMock = stack({ "GET /residents/household-members": json([]) });

      renderWithProviders(<Home />);

      expect(await screen.findByText("Welcome to Charger, Anna")).toBeInTheDocument();
      expect(screen.getByText("Charging starts on 1 July 2026")).toBeInTheDocument();
      expect(screen.getByText("1. Register your charging card")).toBeInTheDocument();
      expect(screen.getByText("2. Charge with clear rates")).toBeInTheDocument();
      expect(screen.getByText("3. Household & billing")).toBeInTheDocument();
      // Main member can already invite household members ahead of move-in, but live charging endpoints are skipped.
      expect(await screen.findByText("Household members")).toBeInTheDocument();
      expect(screen.queryByText("My cards")).not.toBeInTheDocument();
      expect(requests(fetchMock).filter((r) => r.includes("/charge-transactions/") || r.includes("/cards/"))).toEqual([]);
    });

    it("shows an ending notice banner when a future end date is set", async () => {
      signedInAs({
        ...resident,
        residency_start_date: "2026-01-01",
        residency_end_date: "2026-12-31",
        residency_state: "active",
      });
      stack({ "GET /residents/household-members": json([]) });

      renderWithProviders(<Home />);

      expect(await screen.findByText("Your residency ends on 31 December 2026")).toBeInTheDocument();
    });

    it("switches to a read-only view after the residency end date, preserving history and cards without write actions", async () => {
      signedInAs({
        ...resident,
        is_main_member: true,
        residency_start_date: "2025-01-01",
        residency_end_date: "2026-06-30",
        residency_state: "ended",
      });
      const fetchMock = stack();

      renderWithProviders(<Home />);

      expect(await screen.findByText("Your residency ended on 30 June 2026")).toBeInTheDocument();
      expect(await screen.findByText("16.5 kWh")).toBeInTheDocument();
      expect(await screen.findByText("04AABBCC")).toBeInTheDocument();
      expect(screen.queryByText("Do you want to add a new card?")).not.toBeInTheDocument();
      expect(screen.queryByRole("button", { name: /rename card/i })).not.toBeInTheDocument();
      expect(screen.queryByText("Household members")).not.toBeInTheDocument();
      expect(requests(fetchMock).filter((r) => r.includes("/cards/refused") || r.includes("household-members"))).toEqual([]);
    });
  });
});
