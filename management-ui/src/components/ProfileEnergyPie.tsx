import { Pie } from "@ant-design/charts";
import { Empty, theme } from "antd";
import type { ProfileEnergy } from "../services/powerLogService";
import { useThemeMode } from "../theme/themeContext";
import { formatKwh, formatNumber } from "../utils/format";

export const NOT_RECORDED = "Not recorded";

interface ProfileEnergyPieProps {
  energy: ProfileEnergy[];
}

/** The kWh charged per charging profile, one slice per profile. */
const ProfileEnergyPie: React.FC<ProfileEnergyPieProps> = ({ energy }) => {
  const { token } = theme.useToken();
  const { isDark } = useThemeMode();

  const data = energy.map(({ profile, kwh }) => ({ profile: profile ?? NOT_RECORDED, kwh }));
  const total = data.reduce((sum, { kwh }) => sum + kwh, 0);
  if (total <= 0) return <Empty description="No energy charged on a profile yet" />;

  const colors: Record<string, string> = {
    standard: token.colorPrimary,
    boost: token.colorError,
    sunshine: token.colorWarning,
    [NOT_RECORDED]: token.colorBorder,
  };
  const domain = data.map(({ profile }) => profile);
  const share = (kwh: number) => `${formatNumber((kwh / total) * 100, 0)}%`;

  return (
    <div style={{ width: "100%", maxWidth: 420, margin: "0 auto" }} aria-label="Energy per charging profile">
      <Pie
        data={data}
        angleField="kwh"
        colorField="profile"
        innerRadius={0.6}
        height={280}
        autoFit
        theme={isDark ? "classicDark" : "classic"}
        scale={{ color: { domain, range: domain.map((profile) => colors[profile] ?? token.colorInfo) } }}
        label={{ text: (datum: { kwh: number }) => share(datum.kwh), position: "outside" }}
        legend={{ color: { position: "bottom", layout: { justifyContent: "center" } } }}
        tooltip={{
          items: [(datum: { profile: string; kwh: number }) => ({ name: datum.profile, value: `${formatKwh(datum.kwh)} (${share(datum.kwh)})` })],
        }}
      />
    </div>
  );
};

export default ProfileEnergyPie;
