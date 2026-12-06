import { Pie } from "@ant-design/charts";
import { Flex, theme, Typography } from "antd";
import { useThemeMode } from "../theme/themeContext";
import { formatEuro, formatNumber } from "../utils/format";

const { Text } = Typography;

interface CostComparisonPieProps {
  /** What was billed: each day by the strategy in force then. */
  actualCost: number;
  /** The title of the strategy in use today. */
  actualStrategy: string;
  /** What the same energy costs with the other strategy. */
  otherCost: number;
  otherStrategy: string;
}

/** The actual cost next to the cost with the other price type, as two slices, with the difference in words. */
const CostComparisonPie: React.FC<CostComparisonPieProps> = ({ actualCost, actualStrategy, otherCost, otherStrategy }) => {
  const { token } = theme.useToken();
  const { isDark } = useThemeMode();
  const actualLabel = `Actual (${actualStrategy})`;
  const otherLabel = `With ${otherStrategy}`;
  // A slice cannot be negative; with negative market prices a cost can be.
  const data = [
    { type: actualLabel, cost: Math.max(0, actualCost) },
    { type: otherLabel, cost: Math.max(0, otherCost) },
  ];
  const difference = actualCost - otherCost;
  const percent = otherCost > 0 ? (Math.abs(difference) / otherCost) * 100 : 0;

  return (
    <Flex vertical align="center" gap={8}>
      <div style={{ width: "100%", maxWidth: 420 }} aria-label="Actual cost versus the other price type">
        <Pie
          data={data}
          angleField="cost"
          colorField="type"
          innerRadius={0.6}
          height={280}
          autoFit
          theme={isDark ? "classicDark" : "classic"}
          scale={{ color: { domain: [actualLabel, otherLabel], range: [token.colorPrimary, token.colorBorder] } }}
          label={{ text: (datum: { cost: number }) => formatEuro(datum.cost, 0), position: "outside" }}
          legend={{ color: { position: "bottom", layout: { justifyContent: "center" } } }}
          tooltip={{ items: [(datum: { type: string; cost: number }) => ({ name: datum.type, value: formatEuro(datum.cost) })] }}
        />
      </div>
      <Text style={{ textAlign: "center" }}>
        Actually billed <Text strong>{formatEuro(actualCost)}</Text>. With {otherStrategy.toLowerCase()} it would have been{" "}
        <Text strong>{formatEuro(otherCost)}</Text>
        {Math.abs(difference) < 0.005 ? (
          ": the same."
        ) : (
          <>
            , so the current way of billing{" "}
            <Text strong type={difference < 0 ? "success" : "danger"}>
              {difference < 0 ? "saved" : "cost"} {formatEuro(Math.abs(difference))}
              {difference < 0 ? "" : " more"} ({formatNumber(percent, 0)}%)
            </Text>
            .
          </>
        )}
      </Text>
    </Flex>
  );
};

export default CostComparisonPie;
