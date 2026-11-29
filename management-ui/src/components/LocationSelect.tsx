import { Select } from "antd";
import type { LocationInfo } from "../utils/location";
import { locationPlace } from "../utils/location";

interface LocationSelectProps {
  locations: LocationInfo[];
  value?: number;
  onChange?: (value: number) => void;
  disabled?: boolean;
  loading?: boolean;
}

/** Picks one of the locations that management maintains. Search by label, zip code or city. */
const LocationSelect: React.FC<LocationSelectProps> = ({ locations, value, onChange, disabled, loading }) => (
  <Select<number>
    showSearch={{
      filterOption: (input, option) =>
        `${option?.label ?? ""} ${option?.place ?? ""}`.toLowerCase().includes(input.toLowerCase()),
    }}
    placeholder="Choose a location"
    aria-label="Location"
    value={value}
    onChange={onChange}
    disabled={disabled}
    loading={loading}
    options={locations.map((location) => ({
      value: location.id,
      label: location.label,
      place: locationPlace(location),
    }))}
  />
);

export default LocationSelect;
