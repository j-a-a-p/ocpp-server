import { useEffect, useState } from "react";
import { App, Button, Flex, Typography } from "antd";
import { getMyChargingProfile, selectChargingProfile, type MyChargingProfile } from "../services/chargingProfileService";

const { Text } = Typography;

/** "standard" is shown as "Standard". */
const labelOf = (name: string) => name.slice(0, 1).toUpperCase() + name.slice(1);

/**
 * The charging profile in the header: the one in use, and a button for each profile the resident can pick.
 */
const ChargingProfileSwitcher: React.FC = () => {
  const { message } = App.useApp();
  const [choice, setChoice] = useState<MyChargingProfile | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    let cancelled = false;
    getMyChargingProfile()
      .then((loaded) => {
        if (!cancelled) {
          setChoice(loaded);
        }
      })
      .catch((error) => {
        console.error("Error fetching the charging profile:", error);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  if (choice === null) {
    return null;
  }

  const current = choice.profiles.find((profile) => profile.id === choice.selected_id);

  const choose = async (profileId: number) => {
    if (profileId === choice.selected_id || saving) {
      return;
    }
    setSaving(true);
    try {
      setChoice(await selectChargingProfile(profileId));
    } catch (error) {
      console.error("Error changing the charging profile:", error);
      message.error("Could not change the charging profile");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Flex
      className="profile-switcher"
      align="center"
      gap={8}
      role="group"
      aria-label={current ? `Charging profile, currently ${labelOf(current.name)}` : "Charging profile"}
    >
      <Text type="secondary" className="profile-current" style={{ fontSize: 12, whiteSpace: "nowrap" }}>
        {current ? labelOf(current.name) : "Profile"}
      </Text>
      {choice.profiles.map((profile) => {
        const selected = profile.id === choice.selected_id;
        return (
          <Button
            key={profile.id}
            size="small"
            type={selected ? "primary" : "default"}
            aria-pressed={selected}
            title={profile.summary}
            disabled={saving}
            onClick={() => choose(profile.id)}
          >
            {labelOf(profile.name)}
          </Button>
        );
      })}
    </Flex>
  );
};

export default ChargingProfileSwitcher;
