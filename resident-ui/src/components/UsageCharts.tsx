import { Column, DualAxes } from "@ant-design/charts";
import { theme } from "antd";
import { useThemeMode } from "../theme/themeContext";
import { formatEuro, formatKwh, formatNumber } from "../utils/format";
import type { PersonalUsagePoint, TotalUsagePoint } from "../utils/usage";

/** The energy of all chargers per month: your own charges stacked on top of everybody else's. */
export const TotalUsageChart: React.FC<{ data: TotalUsagePoint[] }> = ({ data }) => {
  const { token } = theme.useToken();
  const { isDark } = useThemeMode();

  return (
    <div style={{ padding: "8px 8px 16px" }} aria-label="Total usage per month">
      <Column
        data={data}
        xField="month"
        yField="energy"
        colorField="who"
        stack
        height={280}
        autoFit
        theme={isDark ? "classicDark" : "classic"}
        scale={{ color: { domain: ["Others", "You"], range: [token.colorBorder, token.colorPrimary] } }}
        axis={{
          x: { title: false, labelAutoHide: true },
          y: { title: "kWh", labelFormatter: (value: number) => formatNumber(value, 0) },
        }}
        legend={{ color: { position: "top" } }}
        tooltip={{ items: [(datum: TotalUsagePoint) => ({ name: datum.who, value: formatKwh(datum.energy) })] }}
      />
    </div>
  );
};

/** Your own usage per month as columns (kWh) and what it cost as a line (€). */
export const PersonalUsageChart: React.FC<{ data: PersonalUsagePoint[] }> = ({ data }) => {
  const { token } = theme.useToken();
  const { isDark } = useThemeMode();

  return (
    <div style={{ padding: "8px 8px 16px" }} aria-label="Your usage and cost per month">
      <DualAxes
        data={data}
        xField="month"
        height={280}
        autoFit
        theme={isDark ? "classicDark" : "classic"}
        legend={false}
        children={[
          {
            type: "interval",
            yField: "energy",
            style: { fill: token.colorPrimary, fillOpacity: 0.85, radiusTopLeft: 4, radiusTopRight: 4 },
            axis: {
              x: { title: false, labelAutoHide: true },
              y: { title: "kWh", labelFormatter: (value: number) => formatNumber(value, 0) },
            },
            tooltip: { items: [{ channel: "y", name: "Usage", valueFormatter: (value: number) => formatKwh(value) }] },
          },
          {
            type: "line",
            yField: "cost",
            shapeField: "smooth",
            style: { stroke: token.colorWarning, lineWidth: 2 },
            axis: { y: { position: "right", title: "€", labelFormatter: (value: number) => formatNumber(value, 0) } },
            tooltip: { items: [{ channel: "y", name: "Cost", valueFormatter: (value: number) => formatEuro(value) }] },
          },
        ]}
      />
    </div>
  );
};
