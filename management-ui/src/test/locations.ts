import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { previewLabel } from "../utils/location";

/** A location as the API returns it, with its label made the way the server makes it. */
export const place = (
  id: number,
  street_name: string | null,
  house_number: string | null = null,
  house_number_suffix: string | null = null,
  description: string | null = null,
  zip_code: string | null = "3511 AB",
) => ({
  id, street_name, house_number, house_number_suffix, description,
  zip_code: street_name ? zip_code : null, city: street_name ? "Utrecht" : null,
  label: previewLabel({ street_name, house_number, house_number_suffix, description }),
  household_count: 0, current_household_id: null as number | null,
  invitation: "not_invited" as "active" | "invited" | "expired" | "not_invited",
  main_member_id: null as number | null, main_member_name: null as string | null, main_member_email: null as string | null,
});

export type TestLocation = ReturnType<typeof place>;

export const HOOFD = place(1, "Hoofdstraat", "12");
export const KERK_3A = place(2, "Kerkstraat", "3", "A", null, "3512 CD");
export const KERK_10 = place(3, "Kerkstraat", "10", null, null, "3512 CD");
export const DORPS = place(4, "Dorpsweg", "7", "b");
export const UNIT_A = place(5, null, null, null, "Unit A");
export const LOCATIONS = [HOOFD, KERK_3A, KERK_10, DORPS, UNIT_A];

/** Opens the location field of the open dialog and picks the location with this label. */
export const chooseLocation = async (label: string) => {
  await userEvent.click(within(screen.getByRole("dialog")).getByLabelText("Location"));
  await userEvent.click(await screen.findByText(label, { selector: ".ant-select-item-option-content" }));
};
