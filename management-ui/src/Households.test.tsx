import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import Households from "./Households";
import { chooseLocation, HOOFD, KERK_3A, LOCATIONS, place, DORPS, UNIT_A } from "./test/locations";
import { json, mockFetch, requests } from "./test/mockFetch";
import { renderWithProviders } from "./test/render";

const member = (id: number, full_name: string, is_main_member: boolean, status = "active") => ({
  id, full_name, email: `${full_name.split(" ")[0].toLowerCase()}@example.com`, status, is_main_member,
});

const DORPS_8 = place(6, "Dorpsweg", "8", null, null, "3513 EF");
const locations = [...LOCATIONS, DORPS_8];

const households = [
  {
    id: 1, location_id: HOOFD.id, location: HOOFD,
    start_date: "2026-01-01", end_date: null, state: "active" as const,
    members: [member(1, "Anna Anderson", true), member(2, "Eve Evans", false)],
    last_charged_at: "2026-11-20T09:00:00", charging: true,
  },
  {
    id: 2, location_id: KERK_3A.id, location: KERK_3A,
    start_date: "2027-01-01", end_date: null, state: "upcoming" as const,
    members: [member(3, "Bob Brown", true, "invited")],
    last_charged_at: null, charging: false,
  },
  {
    id: 3, location_id: DORPS_8.id, location: DORPS_8,
    start_date: "2025-01-01", end_date: "2025-12-31", state: "ended" as const,
    members: [member(4, "Carol Clark", true)],
    last_charged_at: "2026-01-05T10:00:00", charging: false,
  },
];

const routes = (list: unknown = households) => ({
  "GET /households/": () => json(list),
  "GET /locations/": json(locations),
});

const lastBody = (fetchMock: ReturnType<typeof mockFetch>, method: string) => {
  const call = fetchMock.mock.calls.find(([, init]) => init?.method === method)!;
  return JSON.parse(String(call[1]?.body));
};

const rowOf = async (text: string) => (await screen.findByText(text)).closest("tr") as HTMLElement;

beforeEach(() => {
  vi.spyOn(console, "error").mockImplementation(() => {});
});

describe("Households", () => {
  it("lists the households with address, residency, members and last charge", async () => {
    mockFetch(routes());

    renderWithProviders(<Households />);

    const hoofdstraat = await rowOf("Hoofdstraat 12");
    expect(within(hoofdstraat).getByText("3511 AB Utrecht")).toBeInTheDocument();
    expect(within(hoofdstraat).getByText("Active")).toBeInTheDocument();
    expect(within(hoofdstraat).getByText("1 Jan 2026 – open")).toBeInTheDocument();
    expect(within(hoofdstraat).getByText("Anna Anderson")).toBeInTheDocument();
    expect(within(hoofdstraat).getByText("Main member")).toBeInTheDocument();
    expect(within(hoofdstraat).getByText("Eve Evans")).toBeInTheDocument();
    expect(within(hoofdstraat).getByText("Charging")).toBeInTheDocument();
    expect(within(hoofdstraat).getByText("20 Nov 2026")).toBeInTheDocument();

    const kerkstraat = screen.getByText("Kerkstraat 3 A").closest("tr") as HTMLElement;
    expect(within(kerkstraat).getByText("Upcoming")).toBeInTheDocument();
    expect(within(kerkstraat).getByText("Invited")).toBeInTheDocument();
    expect(within(kerkstraat).getByText("Never")).toBeInTheDocument();
    expect(within(kerkstraat).queryByText("Charging")).not.toBeInTheDocument();
  });

  it("hides the ended households until asked", async () => {
    mockFetch(routes());
    renderWithProviders(<Households />);
    await screen.findByText("Hoofdstraat 12");

    expect(screen.queryByText("Dorpsweg 8")).not.toBeInTheDocument();
    expect(screen.getByText("2 households")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("switch", { name: "Show ended households" }));

    const dorpsweg = await rowOf("Dorpsweg 8");
    expect(within(dorpsweg).getByText("Ended")).toBeInTheDocument();
    expect(within(dorpsweg).getByText("1 Jan 2025 – 31 Dec 2025")).toBeInTheDocument();
    expect(within(dorpsweg).getByText("5 Jan 2026")).toBeInTheDocument();
    expect(screen.getByText("3 households")).toBeInTheDocument();
  });

  it("finds a household by address or by the name of a member", async () => {
    mockFetch(routes());
    renderWithProviders(<Households />);
    await screen.findByText("Hoofdstraat 12");

    await userEvent.type(screen.getByRole("searchbox", { name: "Search households" }), "bob");

    expect(screen.queryByText("Hoofdstraat 12")).not.toBeInTheDocument();
    expect(screen.getByText("Kerkstraat 3 A")).toBeInTheDocument();
    expect(screen.getByText("1 household")).toBeInTheDocument();
  });

  it("says so when the households cannot be loaded", async () => {
    mockFetch({ "GET /households/": json({}, 500) });

    renderWithProviders(<Households />);

    expect(await screen.findByText("Failed to load households.")).toBeInTheDocument();
  });

  it("edits the location of a household and keeps its dates", async () => {
    const fetchMock = mockFetch({
      ...routes(),
      "PUT /households/1": (_url, init) => json({ ...households[0], ...JSON.parse(String(init?.body)) }),
    });
    renderWithProviders(<Households />);
    const row = await rowOf("Hoofdstraat 12");

    await userEvent.click(within(row).getByRole("button", { name: /edit/i }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByTitle("Hoofdstraat 12")).toBeInTheDocument();
    expect(within(dialog).getByLabelText("Start date")).toHaveValue("2026-01-01");
    await chooseLocation("Unit A");
    await userEvent.click(within(dialog).getByRole("button", { name: "Save" }));

    expect(await screen.findByText("Household updated")).toBeInTheDocument();
    expect(lastBody(fetchMock, "PUT")).toEqual({
      location_id: UNIT_A.id,
      start_date: "2026-01-01",
      end_date: null,
    });
    // The list is read again after saving.
    expect(requests(fetchMock).filter((request) => request.startsWith("GET") && request.endsWith("/households/"))).toHaveLength(2);
  });

  it("sends the end date of an ended household along", async () => {
    const fetchMock = mockFetch({ ...routes(), "PUT /households/3": json(households[2]) });
    renderWithProviders(<Households />);
    await screen.findByText("Hoofdstraat 12");
    await userEvent.click(screen.getByRole("switch", { name: "Show ended households" }));
    const row = await rowOf("Dorpsweg 8");

    await userEvent.click(within(row).getByRole("button", { name: /edit/i }));
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Save" }));

    await screen.findByText("Household updated");
    expect(lastBody(fetchMock, "PUT")).toMatchObject({ start_date: "2025-01-01", end_date: "2025-12-31" });
  });

  it("shows the reason when the API refuses the change and keeps the dialog open", async () => {
    mockFetch({
      ...routes(),
      "PUT /households/1": json({ detail: "This location already has an active resident. Terminate the current residency first." }, 409),
    });
    renderWithProviders(<Households />);
    const row = await rowOf("Hoofdstraat 12");

    await userEvent.click(within(row).getByRole("button", { name: /edit/i }));
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Save" }));

    expect(await screen.findByText(/already has an active resident/)).toBeInTheDocument();
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });

  it("does not add a household without a location", async () => {
    const fetchMock = mockFetch(routes());
    renderWithProviders(<Households />);
    await screen.findByText("Hoofdstraat 12");

    await userEvent.click(screen.getByRole("button", { name: /add household$/i }));
    const dialog = screen.getByRole("dialog");
    await userEvent.type(within(dialog).getByLabelText("Main member"), "Dave Dunn");
    await userEvent.type(within(dialog).getByLabelText("Email"), "dave@example.com");
    await userEvent.click(within(dialog).getByRole("button", { name: /send invitation/i }));

    expect(await screen.findByText("Please choose a location")).toBeInTheDocument();
    expect(requests(fetchMock).filter((request) => request.startsWith("POST"))).toEqual([]);
  });

  it("adds a household by inviting its main member", async () => {
    const fetchMock = mockFetch({ ...routes(), "POST /residents/": json({ id: 9 }) });
    renderWithProviders(<Households />);
    await screen.findByText("Hoofdstraat 12");

    await userEvent.click(screen.getByRole("button", { name: /add household$/i }));
    const dialog = screen.getByRole("dialog");
    await userEvent.type(within(dialog).getByLabelText("Main member"), "Dave Dunn");
    await userEvent.type(within(dialog).getByLabelText("Email"), "dave@example.com");
    await chooseLocation("Dorpsweg 7 b");
    await userEvent.click(within(dialog).getByRole("button", { name: /send invitation/i }));

    expect(await screen.findByText("Household added, the main member is invited")).toBeInTheDocument();
    expect(lastBody(fetchMock, "POST")).toEqual({
      full_name: "Dave Dunn",
      email: "dave@example.com",
      roles: ["resident"],
      location_id: DORPS.id,
      residency_start_date: expect.stringMatching(/^\d{4}-\d{2}-\d{2}$/),
    });
  });

  it("shows the reason when the main member cannot be invited", async () => {
    mockFetch({ ...routes(), "POST /residents/": json({ detail: "Resident with this email already exists" }, 400) });
    renderWithProviders(<Households />);
    await screen.findByText("Hoofdstraat 12");

    await userEvent.click(screen.getByRole("button", { name: /add household$/i }));
    const dialog = screen.getByRole("dialog");
    await userEvent.type(within(dialog).getByLabelText("Main member"), "Anna Again");
    await userEvent.type(within(dialog).getByLabelText("Email"), "anna@example.com");
    await chooseLocation("Unit A");
    await userEvent.click(within(dialog).getByRole("button", { name: /send invitation/i }));

    expect(await screen.findByText("Resident with this email already exists")).toBeInTheDocument();
  });

  it("invites a household member", async () => {
    const fetchMock = mockFetch({ ...routes(), "POST /households/1/members": json({ id: 9 }) });
    renderWithProviders(<Households />);
    const row = await rowOf("Hoofdstraat 12");

    await userEvent.click(within(row).getByRole("button", { name: /add household member at Hoofdstraat 12/i }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText(/Invoices and updates still go to Anna Anderson/)).toBeInTheDocument();
    await userEvent.type(within(dialog).getByLabelText("Full name"), "Partner Pat");
    await userEvent.type(within(dialog).getByLabelText("Email"), "pat@example.com");
    await userEvent.click(within(dialog).getByRole("button", { name: /send invitation/i }));

    expect(await screen.findByText("Household member invited")).toBeInTheDocument();
    expect(lastBody(fetchMock, "POST")).toEqual({ full_name: "Partner Pat", email: "pat@example.com" });
  });

  it("does not add members to a household that has ended", async () => {
    mockFetch(routes());
    renderWithProviders(<Households />);
    await screen.findByText("Hoofdstraat 12");
    await userEvent.click(screen.getByRole("switch", { name: "Show ended households" }));
    const row = await rowOf("Dorpsweg 8");

    await waitFor(() => expect(within(row).getByRole("button", { name: /add household member/i })).toBeDisabled());
  });
});
