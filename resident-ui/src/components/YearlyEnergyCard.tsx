import { lazy, Suspense, useMemo } from "react";
import { Card, Empty, Flex, Spin } from "antd";
import { BarChartOutlined } from "@ant-design/icons";
import type { ChargeTransaction } from "../services/chargeTransactionService";
import { monthlyEnergyPerYear } from "../utils/impact";

// The chart library is large: it is only loaded when this card is shown.
const YearlyEnergyChart = lazy(() => import("./YearlyEnergyChart"));

interface YearlyEnergyCardProps {
  transactions: ChargeTransaction[];
  loading: boolean;
}

/** One row: the energy per month, the latest three years next to each other. */
const YearlyEnergyCard: React.FC<YearlyEnergyCardProps> = ({ transactions, loading }) => {
  const data = useMemo(() => monthlyEnergyPerYear(transactions, 3), [transactions]);

  return (
    <Card
      title={
        <span>
          <BarChartOutlined style={{ marginRight: 8 }} />
          Energy per month, year to year
        </span>
      }
      loading={loading}
    >
      {data.length === 0 ? (
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="No usage yet" />
      ) : (
        <Suspense
          fallback={
            <Flex justify="center" style={{ padding: 32 }}>
              <Spin />
            </Flex>
          }
        >
          <YearlyEnergyChart data={data} />
        </Suspense>
      )}
    </Card>
  );
};

export default YearlyEnergyCard;
