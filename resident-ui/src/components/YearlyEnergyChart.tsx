import { Column } from "@ant-design/charts";
import { theme } from "antd";
import { useThemeMode } from "../theme/themeContext";
import { formatKwh, formatNumber } from "../utils/format";
import type { MonthlyEnergyPoint } from "../utils/impact";

interface YearlyEnergyChartProps {
  data: MonthlyEnergyPoint[];
}

/** The kWh per month, a bar per year next to each other, so a month can be compared with the same month of other years. */
const YearlyEnergyChart: React.FC<YearlyEnergyChartProps> = ({ data }) => {
  const { token } = theme.useToken();
  const { isDark } = useThemeMode();

  // The data is oldest year first and the newest year gets the main color.
  const years = [...new Set(data.map((point) => point.year))];
  const palette = [token.colorPrimary, token.colorPrimaryBorder, token.colorBorder].slice(0, years.length).reverse();

  return (
    <div style={{ padding: "8px 8px 16px" }} aria-label="Energy per month, compared per year">
      <Column
        data={data}
        xField="month"
        yField="energy"
        colorField="year"
        group
        height={280}
        autoFit
        theme={isDark ? "classicDark" : "classic"}
        scale={{ color: { domain: years, range: palette } }}
        axis={{
          x: { title: false },
          y: { title: "kWh", labelFormatter: (value: number) => formatNumber(value, 0) },
        }}
        legend={{ color: { position: "top" } }}
        tooltip={{
          title: "month",
          items: [{ channel: "y", valueFormatter: (value: number) => formatKwh(value) }],
        }}
      />
    </div>
  );
};

export default YearlyEnergyChart;
