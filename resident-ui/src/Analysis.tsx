import { lazy, Suspense, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Alert, Card, Col, Empty, Flex, Row, Spin, Typography } from "antd";
import {
  ArrowLeftOutlined,
  BarChartOutlined,
  EuroOutlined,
  LineChartOutlined,
  PercentageOutlined,
  PieChartOutlined,
  ThunderboltOutlined,
} from "@ant-design/icons";
import AppHeader from "./components/AppHeader";
import StatTile from "./components/StatTile";
import { getUsage, type PriceStrategy, type UsageMonth } from "./services/analysisService";
import { formatEuro, formatKwh, formatNumber } from "./utils/format";
import { monthLabel, myCostWith, OTHER_STRATEGY, personalUsagePoints, STRATEGY_TITLES, totalUsagePoints, usageTotals } from "./utils/usage";

const { Text } = Typography;

// The chart library is large: it is only loaded when a chart is shown.
const TotalUsageChart = lazy(() => import("./components/UsageCharts").then((module) => ({ default: module.TotalUsageChart })));
const PersonalUsageChart = lazy(() => import("./components/UsageCharts").then((module) => ({ default: module.PersonalUsageChart })));
const CostComparisonPie = lazy(() => import("./components/CostComparisonPie"));

const chartFallback = (
  <Flex justify="center" style={{ padding: 32 }}>
    <Spin />
  </Flex>
);

const Analysis: React.FC = () => {
  const [months, setMonths] = useState<UsageMonth[]>([]);
  const [currentStrategy, setCurrentStrategy] = useState<PriceStrategy>("normaal_dal");
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    getUsage()
      .then((usage) => {
        setMonths(usage.months);
        setCurrentStrategy(usage.current_strategy);
      })
      .catch((error) => {
        console.error("Error fetching the usage:", error);
        setFailed(true);
      })
      .finally(() => setLoading(false));
  }, []);

  const totals = useMemo(() => usageTotals(months), [months]);
  const totalData = useMemo(() => totalUsagePoints(months), [months]);
  const personalData = useMemo(() => personalUsagePoints(months), [months]);
  const hasUsage = totals.totalKwh > 0;
  const hasOwnUsage = totals.myKwh > 0;
  const otherStrategy = OTHER_STRATEGY[currentStrategy];
  const otherCost = useMemo(() => myCostWith(months, otherStrategy), [months, otherStrategy]);

  return (
    <>
      <AppHeader />
      <main className="page-container">
        <Link to="/" aria-label="Home" style={{ display: "inline-flex", alignItems: "center", gap: 8, marginBottom: 16 }}>
          <ArrowLeftOutlined />
          Home
        </Link>
        <Row gutter={[16, 16]}>
          {failed && (
            <Col span={24}>
              <Alert type="error" showIcon message="Failed to load the usage" />
            </Col>
          )}
          {months.length > 0 && (
            <Col span={24}>
              <Text type="secondary">
                The past 12 months: {monthLabel(months[0])} to {monthLabel(months[months.length - 1])}.
              </Text>
            </Col>
          )}
          <Col xs={24} sm={12} xl={6}>
            <StatTile title="Used at the chargers" value={totals.totalKwh} formatter={(value) => formatKwh(value)} icon={<ThunderboltOutlined />} loading={loading} />
          </Col>
          <Col xs={24} sm={12} xl={6}>
            <StatTile title="Your usage" value={totals.myKwh} formatter={(value) => formatKwh(value)} icon={<ThunderboltOutlined />} loading={loading} />
          </Col>
          <Col xs={24} sm={12} xl={6}>
            <StatTile
              title="Your share"
              value={totals.myShare * 100}
              formatter={(value) => `${formatNumber(value, 0)}%`}
              icon={<PercentageOutlined />}
              loading={loading}
            />
          </Col>
          <Col xs={24} sm={12} xl={6}>
            <StatTile title="Your cost" value={totals.myCost} formatter={(value) => formatEuro(value)} icon={<EuroOutlined />} loading={loading} />
          </Col>
          <Col span={24}>
            <Card
              title={
                <span>
                  <PieChartOutlined style={{ marginRight: 8 }} />
                  Your actual cost versus the other price type, past 12 months
                </span>
              }
              loading={loading}
            >
              {hasOwnUsage ? (
                <Suspense fallback={chartFallback}>
                  <CostComparisonPie
                    actualCost={totals.myCost}
                    actualStrategy={STRATEGY_TITLES[currentStrategy]}
                    otherCost={otherCost}
                    otherStrategy={STRATEGY_TITLES[otherStrategy]}
                  />
                </Suspense>
              ) : (
                <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="You have not charged yet" />
              )}
            </Card>
          </Col>
          <Col span={24}>
            <Card
              title={
                <span>
                  <BarChartOutlined style={{ marginRight: 8 }} />
                  Total usage per month
                </span>
              }
              loading={loading}
            >
              {hasUsage ? (
                <>
                  <Text type="secondary">The energy charged at the chargers by all residents together. Your part is highlighted.</Text>
                  <Suspense fallback={chartFallback}>
                    <TotalUsageChart data={totalData} />
                  </Suspense>
                </>
              ) : (
                <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="No usage yet" />
              )}
            </Card>
          </Col>
          <Col span={24}>
            <Card
              title={
                <span>
                  <LineChartOutlined style={{ marginRight: 8 }} />
                  Your usage and cost per month
                </span>
              }
              loading={loading}
            >
              {hasOwnUsage ? (
                <>
                  <Text type="secondary">Your own charges: the columns are the energy (kWh), the line is what it cost (€).</Text>
                  <Suspense fallback={chartFallback}>
                    <PersonalUsageChart data={personalData} />
                  </Suspense>
                </>
              ) : (
                <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="You have not charged yet" />
              )}
            </Card>
          </Col>
        </Row>
      </main>
    </>
  );
};

export default Analysis;
