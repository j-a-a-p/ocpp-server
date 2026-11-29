import dayjs from "dayjs";

/** A fixed place where households live, maintained by management: an address, a description, or both. */
export interface LocationInfo {
  id: number;
  street_name: string | null;
  house_number: string | null;
  house_number_suffix: string | null;
  zip_code: string | null;
  city: string | null;
  description: string | null;
  /** What to show: "Hoofdstraat 12 A", "Unit A" or "Hoofdstraat 12 A, Unit A". */
  label: string;
}

/** The key of the accounts without a location, like a manager who does not live anywhere. */
export const NO_LOCATION = "";

export const NO_LOCATION_LABEL = "No location";

/** What makes two locations the same one: the id of the location. Everybody without one has the key NO_LOCATION. */
export const locationKey = ({ location_id }: { location_id?: number | null }): string =>
  location_id != null ? String(location_id) : NO_LOCATION;

/**
 * What the label of a location will be for the fields being typed, like the server makes it: street and number,
 * the description, or both ("Hoofdstraat 12 A, Unit A"). Empty while nothing is filled in.
 */
export const previewLabel = (
  fields: Partial<Pick<LocationInfo, "street_name" | "house_number" | "house_number_suffix" | "description">>,
): string => {
  const clean = (value: string | null | undefined) => (value ?? "").trim().replace(/\s+/g, " ");
  const street = clean(fields.street_name);
  const number = [clean(fields.house_number), clean(fields.house_number_suffix)].filter(Boolean).join(" ");
  const address = street ? [street, number].filter(Boolean).join(" ") : "";
  return [address, clean(fields.description)].filter(Boolean).join(", ");
};

/** The label of a location, or NO_LOCATION_LABEL for none. */
export const locationLabel = (location: Pick<LocationInfo, "label"> | null | undefined): string =>
  location?.label ?? NO_LOCATION_LABEL;

const compareNumbers = (a: string, b: string) => a.localeCompare(b, undefined, { numeric: true });

/**
 * The order of the server: by street, then house number (numerically), suffix and description.
 * Locations that are only a description come last.
 */
export const compareLocations = (a: LocationInfo, b: LocationInfo): number => {
  if (!a.street_name !== !b.street_name) return a.street_name ? -1 : 1;
  return (
    (a.street_name ?? "").localeCompare(b.street_name ?? "") ||
    compareNumbers(a.house_number ?? "", b.house_number ?? "") ||
    (a.house_number_suffix ?? "").localeCompare(b.house_number_suffix ?? "") ||
    (a.description ?? "").localeCompare(b.description ?? "")
  );
};

/** The zip code and the city of a location, as the second line under its label. Empty when not known. */
export const locationPlace = (location: Pick<LocationInfo, "zip_code" | "city"> | null | undefined): string =>
  [location?.zip_code, location?.city].filter(Boolean).join(" ");

export type ResidencyState = "upcoming" | "active" | "ended";

export interface HouseholdFields {
  id: number;
  full_name: string;
  location_id?: number | null;
  location?: LocationInfo | null;
  household_id?: number | null;
  is_main_member?: boolean;
  household_head_id: number | null;
  residency_start_date?: string | null;
  residency_end_date?: string | null;
  residency_state?: ResidencyState | null;
}

export interface HouseholdGroup<T> {
  household_id: number | null;
  start_date: string | null;
  end_date: string | null;
  state: ResidencyState;
  mainMember: T | null;
  members: T[];
}

export interface LocationGroup<T> {
  key: string;
  /** The location, or null for the accounts that have none. */
  location: LocationInfo | null;
  /** What to show for the location, or null for the accounts that have none. */
  label: string | null;
  members: T[];
  households: HouseholdGroup<T>[];
  /** The current open-ended household, or the household with the latest end date. */
  latestHousehold: HouseholdGroup<T> | null;
  activeOrUpcomingHouseholds: HouseholdGroup<T>[];
  endedHouseholds: HouseholdGroup<T>[];
}

export const residencyStateOf = (
  item: Pick<HouseholdFields, "residency_start_date" | "residency_end_date" | "residency_state">,
  today: string = dayjs().format("YYYY-MM-DD"),
): ResidencyState => {
  if (item.residency_state) return item.residency_state;
  if (item.residency_end_date && today > item.residency_end_date) return "ended";
  if (item.residency_start_date && today < item.residency_start_date) return "upcoming";
  return "active";
};

const stateOrder: Record<ResidencyState, number> = { active: 0, upcoming: 1, ended: 2 };

const byHouseholdOrder = <T>(a: HouseholdGroup<T>, b: HouseholdGroup<T>) => {
  if (stateOrder[a.state] !== stateOrder[b.state]) return stateOrder[a.state] - stateOrder[b.state];
  // Active/upcoming ordered earliest start first; ended ordered most recently ended first.
  if (a.state === "ended") {
    return (b.end_date ?? "").localeCompare(a.end_date ?? "");
  }
  return (a.start_date ?? "").localeCompare(b.start_date ?? "");
};

const pickLatestHousehold = <T>(households: HouseholdGroup<T>[]): HouseholdGroup<T> | null => {
  if (households.length === 0) return null;
  const openEnded = households.find((h) => h.end_date === null);
  if (openEnded) return openEnded;
  return [...households].sort((a, b) => (b.end_date ?? "").localeCompare(a.end_date ?? ""))[0];
};

const orderHouseholdMembers = <T extends HouseholdFields>(members: T[]): T[] => {
  const byName = (a: T, b: T) => a.full_name.localeCompare(b.full_name);
  const ids = new Set(members.map((member) => member.id));
  const isMain = (member: T) =>
    member.is_main_member === true ||
    (member.is_main_member === undefined && (member.household_head_id === null || !ids.has(member.household_head_id)));
  const mains = members.filter(isMain).sort(byName);
  const others = members.filter((member) => !isMain(member)).sort(byName);
  return [...mains, ...others];
};

/**
 * Groups residents at one location into their households.
 */
export const groupHouseholds = <T extends HouseholdFields>(
  members: T[],
  today: string = dayjs().format("YYYY-MM-DD"),
): HouseholdGroup<T>[] => {
  const byId = new Map<string, T[]>();
  const ids = new Set(members.map((member) => member.id));

  for (const member of members) {
    const key =
      member.household_id != null
        ? `h:${member.household_id}`
        : member.household_head_id != null && ids.has(member.household_head_id)
          ? `head:${member.household_head_id}`
          : `head:${member.id}`;
    const list = byId.get(key);
    if (list) list.push(member);
    else byId.set(key, [member]);
  }

  return [...byId.values()]
    .map((groupMembers) => {
      const ordered = orderHouseholdMembers(groupMembers);
      const sample = ordered[0];
      const mainMember =
        ordered.find((member) => member.is_main_member === true) ??
        ordered.find((member) => member.household_head_id === null) ??
        sample ??
        null;
      return {
        household_id: sample.household_id ?? null,
        start_date: sample.residency_start_date ?? null,
        end_date: sample.residency_end_date ?? null,
        state: residencyStateOf(sample, today),
        mainMember,
        members: ordered,
      };
    })
    .sort(byHouseholdOrder);
};

/**
 * Groups accounts by location. The locations are in the order of compareLocations, the accounts without a location
 * come last. Within a location households are ordered active, upcoming, then ended, with the main member first
 * followed by household members in order of name.
 */
export const groupByLocation = <T extends HouseholdFields>(
  residents: T[],
  today: string = dayjs().format("YYYY-MM-DD"),
): LocationGroup<T>[] => {
  const groups = new Map<string, { location: LocationInfo | null; members: T[] }>();
  for (const resident of residents) {
    const key = locationKey(resident);
    const group = groups.get(key);
    if (group) group.members.push(resident);
    else groups.set(key, { location: resident.location ?? null, members: [resident] });
  }

  return [...groups.entries()]
    .sort(([keyA, a], [keyB, b]) => {
      if (keyA === NO_LOCATION) return keyB === NO_LOCATION ? 0 : 1;
      if (keyB === NO_LOCATION) return -1;
      if (a.location && b.location) return compareLocations(a.location, b.location);
      return Number(keyA) - Number(keyB);
    })
    .map(([key, group]) => {
      const households = key === NO_LOCATION ? [] : groupHouseholds(group.members, today);
      const members =
        key === NO_LOCATION
          ? [...group.members].sort((a, b) => a.full_name.localeCompare(b.full_name))
          : households.flatMap((household) => household.members);
      return {
        key,
        location: group.location,
        label: key === NO_LOCATION ? null : locationLabel(group.location),
        members,
        households,
        latestHousehold: key === NO_LOCATION ? null : pickLatestHousehold(households),
        activeOrUpcomingHouseholds: households.filter((h) => h.state !== "ended"),
        endedHouseholds: households.filter((h) => h.state === "ended"),
      };
    });
};
