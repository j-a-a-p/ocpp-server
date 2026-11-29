import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import Locations from "./Locations";
import { HOOFD, KERK_3A, place, UNIT_A } from "./test/locations";
import { json, mockFetch, requests } from "./test/mockFetch";
import { renderWithProviders } from "./test/render";

const occupied = { ...HOOFD, household_count: 2, current_household_id: 7 };
const used = { ...KERK_3A, household_count: 1, current_household_id: null };
const list = [occupied, used, UNIT_A];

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
  it("lists the locations with their place, whether someone lives there and how many households had it", async () => {
    mockFetch(routes());

    renderWithProviders(<Locations />);

    const hoofdstraat = await rowOf("Hoofdstraat 12");
    expect(within(hoofdstraat).getByText("3511 AB Utrecht")).toBeInTheDocument();
    expect(within(hoofdstraat).getByText("Occupied")).toBeInTheDocument();
    expect(within(hoofdstraat).getByText("2")).toBeInTheDocument();
    const kerkstraat = await rowOf("Kerkstraat 3 A");
    expect(within(kerkstraat).getByText("Vacant")).toBeInTheDocument();
    // A description alone has no place to show.
    const unit = await rowOf("Unit A");
    expect(within(unit).getByText("Vacant")).toBeInTheDocument();
    expect(within(unit).queryByText(/Utrecht/)).not.toBeInTheDocument();
    expect(screen.getByText("3 locations")).toBeInTheDocument();
  });

  it("finds a location by its label or its place", async () => {
    mockFetch(routes());
    renderWithProviders(<Locations />);
    await screen.findByText("Hoofdstraat 12");

    await userEvent.type(screen.getByRole("searchbox", { name: "Search locations" }), "3512");

    expect(screen.queryByText("Hoofdstraat 12")).not.toBeInTheDocument();
    expect(screen.getByText("Kerkstraat 3 A")).toBeInTheDocument();
    expect(screen.getByText("1 location")).toBeInTheDocument();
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
    const fetchMock = mockFetch({ ...routes(), "PUT /locations/1": json(occupied) });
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
