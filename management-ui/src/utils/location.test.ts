import { describe, expect, it } from "vitest";
import { compareLocations, groupByLocation, locationKey, locationLabel, locationPlace, NO_LOCATION, previewLabel, type LocationInfo } from "./location";

let nextId = 1;
const place = (
  street_name: string | null,
  house_number: string | null = null,
  house_number_suffix: string | null = null,
  description: string | null = null,
): LocationInfo => {
  const address = [street_name, [house_number, house_number_suffix].filter(Boolean).join(" ")].filter(Boolean).join(" ");
  return {
    id: nextId++, street_name, house_number, house_number_suffix, zip_code: null, city: null, description,
    label: [address, description].filter(Boolean).join(", "),
  };
};

describe("locationKey and locationLabel", () => {
  it("identifies a location by its id", () => {
    expect(locationKey({ location_id: 4 })).toBe("4");
    expect(locationKey({ location_id: 4 })).not.toBe(locationKey({ location_id: 5 }));
  });

  it("gives everybody without a location the same key and label", () => {
    expect(locationKey({ location_id: null })).toBe(NO_LOCATION);
    expect(locationKey({})).toBe(NO_LOCATION);
    expect(locationLabel(null)).toBe("No location");
  });

  it("shows the label that the server made", () => {
    expect(locationLabel(place("Hoofdstraat", "12", "A"))).toBe("Hoofdstraat 12 A");
    expect(locationLabel(place(null, null, null, "Unit A"))).toBe("Unit A");
  });
});

describe("previewLabel", () => {
  it("shows what the server will show for the fields being typed", () => {
    expect(previewLabel({ street_name: "Hoofdstraat", house_number: "12", house_number_suffix: "A" })).toBe("Hoofdstraat 12 A");
    expect(previewLabel({ street_name: " Hoofdstraat ", house_number: "12", description: "Unit  A" })).toBe("Hoofdstraat 12, Unit A");
    expect(previewLabel({ description: "Unit A" })).toBe("Unit A");
    expect(previewLabel({ street_name: "Industrieweg" })).toBe("Industrieweg");
  });

  it("is empty while nothing is filled in, and ignores a number without a street", () => {
    expect(previewLabel({})).toBe("");
    expect(previewLabel({ street_name: " ", description: "" })).toBe("");
    expect(previewLabel({ house_number: "12", description: "Unit A" })).toBe("Unit A");
  });
});

describe("locationPlace", () => {
  it("is the zip code and the city, as far as they are known", () => {
    expect(locationPlace({ zip_code: "3511 AB", city: "Utrecht" })).toBe("3511 AB Utrecht");
    expect(locationPlace({ zip_code: null, city: "Utrecht" })).toBe("Utrecht");
    expect(locationPlace({ zip_code: null, city: null })).toBe("");
    expect(locationPlace(null)).toBe("");
  });
});

describe("compareLocations", () => {
  it("orders by street, then number as a number, then suffix, then description, with descriptions on their own last", () => {
    const locations = [
      place(null, null, null, "Unit B"),
      place("Kerkstraat", "10"),
      place("Hoofdstraat", "12", null, "Unit B"),
      place("Hoofdstraat", "12", null, "Unit A"),
      place("Kerkstraat", "3", "B"),
      place(null, null, null, "Unit A"),
      place("Kerkstraat", "3", "A"),
    ];

    expect(locations.sort(compareLocations).map((location) => location.label)).toEqual([
      "Hoofdstraat 12, Unit A", "Hoofdstraat 12, Unit B", "Kerkstraat 3 A", "Kerkstraat 3 B", "Kerkstraat 10", "Unit A", "Unit B",
    ]);
  });
});

describe("groupByLocation", () => {
  const person = (
    id: number,
    full_name: string,
    location: LocationInfo | null = null,
    household_head_id: number | null = null,
  ) => ({ id, full_name, household_head_id, location_id: location?.id ?? null, location });

  it("orders the locations like the server and puts the accounts without a location last", () => {
    const kerk3b = place("Kerkstraat", "3", "B");
    const kerk3a = place("Kerkstraat", "3", "A");
    const kerk10 = place("Kerkstraat", "10");
    const hoofd = place("Hoofdstraat", "12");
    const unit = place(null, null, null, "Unit A");

    const groups = groupByLocation([
      person(1, "A", kerk3b),
      person(2, "B"),
      person(3, "C", kerk10),
      person(4, "D", kerk3a),
      person(5, "E", unit),
      person(6, "F", hoofd),
    ]);

    expect(groups.map((group) => group.label)).toEqual([
      "Hoofdstraat 12", "Kerkstraat 3 A", "Kerkstraat 3 B", "Kerkstraat 10", "Unit A", null,
    ]);
  });

  it("keeps the units at one address apart", () => {
    const a = place("Hoofdstraat", "12", null, "Unit A");
    const b = place("Hoofdstraat", "12", null, "Unit B");

    const groups = groupByLocation([person(1, "A", a), person(2, "B", b), person(3, "C", a)]);

    expect(groups.map((group) => [group.label, group.members.length])).toEqual([
      ["Hoofdstraat 12, Unit A", 2],
      ["Hoofdstraat 12, Unit B", 1],
    ]);
  });

  it("puts the resident first and then their household members, each in order of name", () => {
    const home = place("Hoofdstraat", "12");
    const [group] = groupByLocation([person(3, "Zoe", home, 1), person(1, "Wim", home), person(2, "Ann", home, 1)]);

    expect(group.members.map((member) => member.full_name)).toEqual(["Wim", "Ann", "Zoe"]);
  });

  it("orders active households before upcoming and ended households, and picks the open-ended one as latest", () => {
    const home = place("Hoofdstraat", "12");
    const [group] = groupByLocation(
      [
        { ...person(1, "Past", home), household_id: 1, is_main_member: true, residency_start_date: "2025-01-01", residency_end_date: "2025-12-31", residency_state: "ended" as const },
        { ...person(2, "Next", home), household_id: 3, is_main_member: true, residency_start_date: "2026-07-01", residency_end_date: null, residency_state: "upcoming" as const },
        { ...person(3, "Now", home), household_id: 2, is_main_member: true, residency_start_date: "2026-01-01", residency_end_date: "2026-06-30", residency_state: "active" as const },
      ],
      "2026-05-01",
    );

    expect(group.households.map((h) => h.household_id)).toEqual([2, 3, 1]);
    expect(group.latestHousehold?.household_id).toBe(3);
    expect(group.endedHouseholds.map((h) => h.household_id)).toEqual([1]);
  });
});
