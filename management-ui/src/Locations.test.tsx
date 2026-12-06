import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import Locations from "./Locations";
import { HOOFD, KERK_10, KERK_3A, place, UNIT_A } from "./test/locations";
import { json, mockFetch, requests } from "./test/mockFetch";
import { renderWithProviders } from "./test/render";

const active = {
  ...HOOFD, household_count: 2, current_household_id: 7, invitation: "active" as const,
  main_member_id: 11, main_member_name: "Anna de Vries", main_member_email: "anna@example.com",
};
const expired = {
  ...KERK_3A, household_count: 1, current_household_id: 8, invitation: "expired" as const,
  main_member_id: 12, main_member_name: "Bram Bakker", main_member_email: "bram@example.com",
};
const invited = {
  ...KERK_10, household_count: 1, current_household_id: null, invitation: "invited" as const,
  main_member_id: 13, main_member_name: "Chris Smit", main_member_email: "chris@example.com",
};
// Nobody was invited here.
const notInvited = UNIT_A;
const list = [active, expired, invited, notInvited];

const routes = (locations: unknown = list) => ({ "GET /locations/": () => json(locations) });

const lastBody = (fetchMock: ReturnType<typeof mockFetch>, method: string) => {
  const call = fetchMock.mock.calls.find(([, init]) => init?.method === method)!;
  return JSON.parse(String(call[1]?.body));
};

const rowOf = async (text: string) => (await screen.findByText(text)).closest("tr") as HTMLElement;

beforeEach(() => {
  vi.spyOn(console, "error").mockImplementation(() => {});
});

describe("Locations", () => {
  it("lists the locations with their place, where the main member stands and how many households had it", async () => {
    mockFetch(routes());

    renderWithProviders(<Locations />);

    const hoofdstraat = await rowOf("Hoofdstraat 12");
    expect(within(hoofdstraat).getByText("3511 AB Utrecht")).toBeInTheDocument();
    expect(within(hoofdstraat).getByText("Active")).toBeInTheDocument();
    expect(within(hoofdstraat).getByText("Anna de Vries · anna@example.com")).toBeInTheDocument();
    expect(within(hoofdstraat).getByText("2")).toBeInTheDocument();
    const kerkstraat = await rowOf("Kerkstraat 3 A");
    expect(within(kerkstraat).getByText("Invitation expired")).toBeInTheDocument();
    expect(within(kerkstraat).getByText("Bram Bakker · bram@example.com")).toBeInTheDocument();
    const kerkstraat10 = await rowOf("Kerkstraat 10");
    expect(within(kerkstraat10).getByText("Invited")).toBeInTheDocument();
    // A description alone has no place to show, and nobody was invited.
    const unit = await rowOf("Unit A");
    expect(within(unit).getByText("Not invited")).toBeInTheDocument();
    expect(within(unit).queryByText(/Utrecht/)).not.toBeInTheDocument();
    expect(screen.getByText("4 locations")).toBeInTheDocument();
  });

  it("does not track occupancy", async () => {
    mockFetch(routes());

    renderWithProviders(<Locations />);
    await screen.findByText("Hoofdstraat 12");

    expect(screen.queryByText("Occupied")).not.toBeInTheDocument();
    expect(screen.queryByText("Vacant")).not.toBeInTheDocument();
  });

  it("offers Invite where nobody was invited and Re-invite where the invitation expired, and nowhere else", async () => {
    mockFetch(routes());

    renderWithProviders(<Locations />);

    const unit = await rowOf("Unit A");
    expect(within(unit).getByRole("button", { name: "Invite a resident to Unit A" })).toBeInTheDocument();
    expect(within(unit).queryByRole("button", { name: /Re-invite|again/ })).not.toBeInTheDocument();
    const kerkstraat = await rowOf("Kerkstraat 3 A");
    expect(within(kerkstraat).getByRole("button", { name: "Send the invitation again for Kerkstraat 3 A" })).toBeInTheDocument();
    expect(within(kerkstraat).queryByRole("button", { name: /Invite a resident/ })).not.toBeInTheDocument();
    for (const label of ["Hoofdstraat 12", "Kerkstraat 10"]) {
      const row = await rowOf(label);
      expect(within(row).queryByRole("button", { name: /Invite a resident|again/ })).not.toBeInTheDocument();
    }
  });

  it("invites a resident to a location nobody was invited to", async () => {
    const fetchMock = mockFetch({ ...routes(), "POST /residents/": json({ id: 20 }) });
    renderWithProviders(<Locations />);
    const row = await rowOf("Unit A");

    await userEvent.click(within(row).getByRole("button", { name: "Invite a resident to Unit A" }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText("Invite a resident to Unit A")).toBeInTheDocument();
    await userEvent.type(within(dialog).getByLabelText("Main member"), "Dora Dijk");
    await userEvent.type(within(dialog).getByLabelText("Email"), "dora@example.com");
    await userEvent.click(within(dialog).getByRole("button", { name: "Send invitation" }));

    expect(await screen.findByText("Invitation sent to dora@example.com")).toBeInTheDocument();
    // The location is the one of the row, the account is a resident and the residency starts today.
    expect(lastBody(fetchMock, "POST")).toEqual({
      full_name: "Dora Dijk",
      email: "dora@example.com",
      location_id: 5,
      roles: ["resident"],
      residency_start_date: expect.stringMatching(/^\d{4}-\d{2}-\d{2}$/),
    });
    // The list is read again, to show the new invitation.
    expect(requests(fetchMock).filter((request) => request.startsWith("GET") && request.endsWith("/locations/"))).toHaveLength(2);
  });

  it("needs a name and a valid email to invite", async () => {
    const fetchMock = mockFetch(routes());
    renderWithProviders(<Locations />);
    const row = await rowOf("Unit A");

    await userEvent.click(within(row).getByRole("button", { name: "Invite a resident to Unit A" }));
    const dialog = screen.getByRole("dialog");
    await userEvent.type(within(dialog).getByLabelText("Email"), "not-an-email");
    await userEvent.click(within(dialog).getByRole("button", { name: "Send invitation" }));

    expect(await screen.findByText("Please enter full name")).toBeInTheDocument();
    expect(screen.getByText("Please enter a valid email")).toBeInTheDocument();
    expect(requests(fetchMock).filter((request) => request.startsWith("POST"))).toEqual([]);
  });

  it("shows the reason when the invitation is refused and keeps the dialog open", async () => {
    mockFetch({ ...routes(), "POST /residents/": json({ detail: "Resident with this email already exists" }, 400) });
    renderWithProviders(<Locations />);
    const row = await rowOf("Unit A");

    await userEvent.click(within(row).getByRole("button", { name: "Invite a resident to Unit A" }));
    const dialog = screen.getByRole("dialog");
    await userEvent.type(within(dialog).getByLabelText("Main member"), "Dora Dijk");
    await userEvent.type(within(dialog).getByLabelText("Email"), "dora@example.com");
    await userEvent.click(within(dialog).getByRole("button", { name: "Send invitation" }));

    expect(await screen.findByText("Resident with this email already exists")).toBeInTheDocument();
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });

  it("sends the invitation again to the main member whose invitation expired", async () => {
    const fetchMock = mockFetch({ ...routes(), "POST /residents/12/send-invitation": json({ id: 12 }) });
    renderWithProviders(<Locations />);
    const row = await rowOf("Kerkstraat 3 A");

    await userEvent.click(within(row).getByRole("button", { name: "Send the invitation again for Kerkstraat 3 A" }));

    expect(await screen.findByText("Invitation sent to bram@example.com")).toBeInTheDocument();
    expect(requests(fetchMock)).toContainEqual(expect.stringMatching(/^POST .*\/residents\/12\/send-invitation$/));
    expect(requests(fetchMock).filter((request) => request.startsWith("GET") && request.endsWith("/locations/"))).toHaveLength(2);
  });

  it("shows the reason when the invitation cannot be sent again", async () => {
    mockFetch({ ...routes(), "POST /residents/12/send-invitation": json({ detail: "Failed to send invitation email. Please try again." }, 500) });
    renderWithProviders(<Locations />);
    const row = await rowOf("Kerkstraat 3 A");

    await userEvent.click(within(row).getByRole("button", { name: "Send the invitation again for Kerkstraat 3 A" }));

    expect(await screen.findByText("Failed to send invitation email. Please try again.")).toBeInTheDocument();
  });

  it("filters the locations on where the main member stands", async () => {
    mockFetch(routes());
    renderWithProviders(<Locations />);
    await screen.findByText("Hoofdstraat 12");

    await userEvent.click(screen.getByRole("button", { name: /filter/i }));
    await waitFor(() => expect(document.querySelector(".ant-table-filter-dropdown")).not.toBeNull());
    const dropdown = within(document.querySelector(".ant-table-filter-dropdown") as HTMLElement);
    await userEvent.click(dropdown.getByText("Not invited"));
    await userEvent.click(dropdown.getByRole("button", { name: "OK" }));

    await waitFor(() => expect(screen.queryByText("Hoofdstraat 12")).not.toBeInTheDocument());
    expect(screen.getByText("Unit A")).toBeInTheDocument();
    expect(screen.queryByText("Kerkstraat 3 A")).not.toBeInTheDocument();
  });

  it("finds a location by its label or its place", async () => {
    mockFetch(routes());
    renderWithProviders(<Locations />);
    await screen.findByText("Hoofdstraat 12");

    await userEvent.type(screen.getByRole("searchbox", { name: "Search locations" }), "3512");

    expect(screen.queryByText("Hoofdstraat 12")).not.toBeInTheDocument();
    expect(screen.getByText("Kerkstraat 3 A")).toBeInTheDocument();
    expect(screen.getByText("Kerkstraat 10")).toBeInTheDocument();
    expect(screen.getByText("2 locations")).toBeInTheDocument();
  });

  it("says so when the locations cannot be loaded", async () => {
    mockFetch({ "GET /locations/": json({}, 500) });

    renderWithProviders(<Locations />);

    expect(await screen.findByText("Failed to load locations.")).toBeInTheDocument();
  });

  it("adds an address and shows how it will be displayed", async () => {
    const fetchMock = mockFetch({ ...routes(), "POST /locations/": json(place(9, "Molenlaan", "5"), 201) });
    renderWithProviders(<Locations />);
    await screen.findByText("Hoofdstraat 12");

    await userEvent.click(screen.getByRole("button", { name: /add location/i }));
    const dialog = screen.getByRole("dialog");
    await userEvent.type(within(dialog).getByLabelText("Street name"), "Molenlaan");
    await userEvent.type(within(dialog).getByLabelText("House number"), "5");
    await userEvent.type(within(dialog).getByLabelText("Suffix"), "B");
    await userEvent.type(within(dialog).getByLabelText("Zip code"), "3514 GH");
    await userEvent.type(within(dialog).getByLabelText("City"), "Utrecht");
    expect(within(dialog).getByText("Molenlaan 5 B")).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole("button", { name: "Save" }));

    expect(await screen.findByText("Location added")).toBeInTheDocument();
    expect(lastBody(fetchMock, "POST")).toEqual({
      street_name: "Molenlaan",
      house_number: "5",
      house_number_suffix: "B",
      zip_code: "3514 GH",
      city: "Utrecht",
      description: null,
    });
    // The list is read again after saving.
    expect(requests(fetchMock).filter((request) => request.startsWith("GET") && request.endsWith("/locations/"))).toHaveLength(2);
  });

  it("adds a location that is only a description", async () => {
    const fetchMock = mockFetch({ ...routes(), "POST /locations/": json(place(9, null, null, null, "Unit B"), 201) });
    renderWithProviders(<Locations />);
    await screen.findByText("Hoofdstraat 12");

    await userEvent.click(screen.getByRole("button", { name: /add location/i }));
    const dialog = screen.getByRole("dialog");
    // Without a street there is no number, zip code or city to fill in.
    expect(within(dialog).getByLabelText("House number")).toBeDisabled();
    expect(within(dialog).getByLabelText("Zip code")).toBeDisabled();
    expect(within(dialog).getByLabelText("City")).toBeDisabled();
    await userEvent.type(within(dialog).getByLabelText("Description"), "Unit B");
    await userEvent.click(within(dialog).getByRole("button", { name: "Save" }));

    expect(await screen.findByText("Location added")).toBeInTheDocument();
    expect(lastBody(fetchMock, "POST")).toEqual({
      street_name: null,
      house_number: null,
      house_number_suffix: null,
      zip_code: null,
      city: null,
      description: "Unit B",
    });
  });

  it("needs a street or a description", async () => {
    const fetchMock = mockFetch(routes());
    renderWithProviders(<Locations />);
    await screen.findByText("Hoofdstraat 12");

    await userEvent.click(screen.getByRole("button", { name: /add location/i }));
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Save" }));

    expect((await screen.findAllByText("Enter a street name or a description")).length).toBeGreaterThan(0);
    expect(requests(fetchMock).filter((request) => request.startsWith("POST"))).toEqual([]);
  });

  it("edits a location and does not send the number of a street that was cleared", async () => {
    const fetchMock = mockFetch({ ...routes(), "PUT /locations/1": json(active) });
    renderWithProviders(<Locations />);
    const row = await rowOf("Hoofdstraat 12");

    await userEvent.click(within(row).getByRole("button", { name: /edit/i }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByLabelText("Street name")).toHaveValue("Hoofdstraat");
    expect(within(dialog).getByLabelText("House number")).toHaveValue("12");
    await userEvent.clear(within(dialog).getByLabelText("Street name"));
    await userEvent.type(within(dialog).getByLabelText("Description"), "Office");
    expect(within(dialog).getByText("Office")).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole("button", { name: "Save" }));

    expect(await screen.findByText("Location updated")).toBeInTheDocument();
    expect(lastBody(fetchMock, "PUT")).toEqual({
      street_name: null,
      house_number: null,
      house_number_suffix: null,
      zip_code: null,
      city: null,
      description: "Office",
    });
  });

  it("shows the reason when the API refuses the location and keeps the dialog open", async () => {
    mockFetch({ ...routes(), "POST /locations/": json({ detail: "This location already exists" }, 409) });
    renderWithProviders(<Locations />);
    await screen.findByText("Hoofdstraat 12");

    await userEvent.click(screen.getByRole("button", { name: /add location/i }));
    await userEvent.type(within(screen.getByRole("dialog")).getByLabelText("Description"), "Unit A");
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Save" }));

    expect(await screen.findByText("This location already exists")).toBeInTheDocument();
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });

  it("removes a location after asking", async () => {
    const fetchMock = mockFetch({ ...routes(), "DELETE /locations/5": new Response(null, { status: 204 }) });
    renderWithProviders(<Locations />);
    const row = await rowOf("Unit A");

    await userEvent.click(within(row).getByRole("button", { name: "Remove Unit A" }));
    expect(await screen.findByText("Remove Unit A?")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Remove" }));

    expect(await screen.findByText("Location removed")).toBeInTheDocument();
    expect(requests(fetchMock)).toContainEqual(expect.stringMatching(/^DELETE .*\/locations\/5$/));
  });

  it("keeps a location that households live or lived at", async () => {
    mockFetch(routes());
    renderWithProviders(<Locations />);
    const row = await rowOf("Kerkstraat 3 A");

    await waitFor(() => expect(within(row).getByRole("button", { name: "Remove Kerkstraat 3 A" })).toBeDisabled());
  });
});
