import { useEffect, useMemo, useState } from "react";
import { Alert, App, Card, Col, Empty, Flex, Row, Spin, Table, Tag, theme, Tooltip, Typography } from "antd";
import { EuroOutlined, SwapOutlined, ThunderboltOutlined, WarningOutlined } from "@ant-design/icons";
import dayjs from "dayjs";
import CostComparisonPie from "./components/CostComparisonPie";
import StatTile from "./components/StatTile";
import { getStrategyCosts, type BilledStrategy, type StrategyCostMonth, type StrategyCosts } from "./services/analysisService";
import type { EnergyPriceType } from "./services/energyPriceService";
import { cheapest, dayAheadDifference, totalsOf } from "./utils/analysis";
import { formatEuro, formatKwh, formatNumber } from "./utils/format";

const { Text } = Typography;

const STRATEGY_TITLES: Record<EnergyPriceType, string> = {
  normaal_dal: "Normaal and dal",
  day_ahead_15min: "Day ahead 15 min",
};

const OTHER_STRATEGY: Record<EnergyPriceType, EnergyPriceType> = { normaal_dal: "day_ahead_15min", day_ahead_15min: "normaal_dal" };

const BILLED_TITLES: Record<BilledStrategy, string> = { ...STRATEGY_TITLES, mixed: "Switched" };

const monthLabel = (month: Pick<StrategyCostMonth, "year" | "month">) => dayjs(new Date(month.year, month.month - 1, 1)).format("MMM YYYY");

const formatPercent = (share: number) => `${formatNumber(share * 100, 0)}%`;

/** A cost with a plus or minus sign: what day ahead costs more (+) or less (-) than normaal and dal. */
const formatDifference = (value: number) => `${value > 0 ? "+" : value < 0 ? "−" : ""}${formatEuro(Math.abs(value))}`;

const Analysis: React.FC = () => {
  const { message } = App.useApp();
  const { token } = theme.useToken();
  const [costs, setCosts] = useState<StrategyCosts | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    getStrategyCosts()
      .then(setCosts)
      .catch((error) => {
        console.error("Failed to load the analysis:", error);
        message.error("Failed to load the analysis.");
      })
      .finally(() => setLoading(false));
  }, [message]);

  const months = useMemo(() => costs?.months ?? [], [costs]);
  const totals = useMemo(() => totalsOf(months), [months]);
  // The table has the months with charges, the newest first.
  const tableMonths = useMemo(() => months.filter((month) => month.energy_kwh > 0).reverse(), [months]);

  if (loading) {
    return (
      <Flex justify="center" style={{ padding: 64 }}>
        <Spin size="large" />
      </Flex>
    );
  }

  if (!costs || totals.energy_kwh === 0) {
    return (
      <Card>
        <Empty description="No charges to analyse yet" />
      </Card>
    );
  }

  const current = costs.current_strategy;
  const other = OTHER_STRATEGY[current];
  const otherCost = other === "normaal_dal" ? totals.normaal_dal_cost : totals.day_ahead_cost;
  const saving = otherCost - totals.billed_cost;
  const difference = totals.day_ahead_cost - totals.normaal_dal_cost;
  const incomplete = months.filter((month) => month.energy_kwh > 0 && month.day_ahead_coverage < 0.995);
  const currentTag = (strategy: EnergyPriceType) =>
    strategy === current ? (
      <Tag color="success" style={{ marginInlineStart: 6 }}>
        Current
      </Tag>
    ) : null;

  return (
    <Flex vertical gap={16}>
      <Card size="small">
        <Flex vertical gap={4}>
          <Flex align="center" gap={8} wrap>
            <Text strong>Current pricing strategy:</Text>
            <Tag color="success" style={{ margin: 0 }}>
              {STRATEGY_TITLES[current]}
            </Tag>
          </Flex>
          <Text type="secondary">
            The past 12 months ({monthLabel(months[0])} to {monthLabel(months[months.length - 1])}): the same charged energy priced with
            each strategy, from the real measurements. Day ahead is the market price per 15 minutes plus the markup, energy tax and VAT of
            the energy price settings; normaal and dal are the tariffs as entered. Both include energy tax and VAT.
          </Text>
        </Flex>
      </Card>

      {costs.day_ahead_prices_from === null && (
        <Alert
          type="warning"
          showIcon
          message="No day-ahead prices are stored yet"
          description="They are retrieved in the background. Until then the day-ahead column is the tariff."
        />
      )}
      {costs.day_ahead_prices_from !== null && incomplete.length > 0 && (
        <Alert
          type="warning"
          showIcon
          message={`The market price is missing for ${formatPercent(1 - totals.day_ahead_coverage)} of the energy`}
          description={`Energy without a stored market price is priced with the tariff, so the day-ahead cost of ${incomplete
            .map(monthLabel)
            .join(", ")} is less reliable. Stored day-ahead prices: ${
            costs.day_ahead_prices_from ? dayjs(costs.day_ahead_prices_from).format("D MMM YYYY") : "-"
          } to ${costs.day_ahead_prices_until ? dayjs(costs.day_ahead_prices_until).format("D MMM YYYY") : "-"}.`}
        />
      )}

      <Row gutter={[16, 16]}>
        <Col xs={24} sm={12} xl={6}>
          <StatTile title="Energy charged" value={totals.energy_kwh} formatter={(value) => formatKwh(value, 1)} icon={<ThunderboltOutlined />} />
        </Col>
        <Col xs={24} sm={12} xl={6}>
          <StatTile title="Actually billed" value={totals.billed_cost} formatter={(value) => formatEuro(value)} icon={<EuroOutlined />} />
        </Col>
        <Col xs={24} sm={12} xl={6}>
          <StatTile title={`With ${STRATEGY_TITLES[other].toLowerCase()}`} value={otherCost} formatter={(value) => formatEuro(value)} icon={<EuroOutlined />} />
        </Col>
        <Col xs={24} sm={12} xl={6}>
          <StatTile
            title={saving >= 0 ? "Saved by the current billing" : "Extra cost of the current billing"}
            value={Math.abs(saving)}
            formatter={(value) => formatEuro(value)}
            icon={<SwapOutlined />}
            color={saving >= 0 ? token.colorSuccess : token.colorError}
            background={saving >= 0 ? token.colorSuccessBg : token.colorErrorBg}
          />
        </Col>
      </Row>

      <Card title="Actual cost versus the other price type, past 12 months">
        <CostComparisonPie
          actualCost={totals.billed_cost}
          actualStrategy={STRATEGY_TITLES[current]}
          otherCost={otherCost}
          otherStrategy={STRATEGY_TITLES[other]}
        />
      </Card>

      <Card title="Month by month" styles={{ body: { padding: 0 } }}>
        <Table<StrategyCostMonth>
          dataSource={tableMonths}
          rowKey={(month) => `${month.year}-${month.month}`}
          pagination={false}
          size="middle"
          scroll={{ x: "max-content" }}
          columns={[
            {
              title: "Month",
              key: "month",
              render: (_, month) => <Text strong>{monthLabel(month)}</Text>,
            },
            {
              title: "Energy",
              dataIndex: "energy_kwh",
              key: "energy",
              align: "right",
              render: (energy: number) => formatKwh(energy, 1),
            },
            {
              title: <>Normaal and dal{currentTag("normaal_dal")}</>,
              dataIndex: "normaal_dal_cost",
              key: "normaal_dal",
              align: "right",
              render: (cost: number, month) => (
                <Text strong={cheapest(month) === "normaal_dal"} type={cheapest(month) === "normaal_dal" ? "success" : undefined}>
                  {formatEuro(cost)}
                </Text>
              ),
            },
            {
              title: <>Day ahead 15 min{currentTag("day_ahead_15min")}</>,
              dataIndex: "day_ahead_cost",
              key: "day_ahead",
              align: "right",
              render: (cost: number, month) => (
                <Flex justify="flex-end" align="center" gap={6}>
                  {month.day_ahead_coverage < 0.995 && (
                    <Tooltip title={`Only ${formatPercent(month.day_ahead_coverage)} of the energy has a stored market price; the rest is priced with the tariff.`}>
                      <WarningOutlined aria-label="Incomplete market prices" style={{ color: token.colorWarning }} />
                    </Tooltip>
                  )}
                  <Text strong={cheapest(month) === "day_ahead_15min"} type={cheapest(month) === "day_ahead_15min" ? "success" : undefined}>
                    {formatEuro(cost)}
                  </Text>
                </Flex>
              ),
            },
            {
              title: "Difference",
              key: "difference",
              align: "right",
              render: (_, month) => {
                const value = dayAheadDifference(month);
                return <Text type={cheapest(month) === "equal" ? "secondary" : value < 0 ? "success" : "danger"}>{formatDifference(value)}</Text>;
              },
            },
            {
              title: "Billed",
              key: "billed",
              align: "right",
              render: (_, month) => (
                <Flex justify="flex-end" align="center" gap={8}>
                  <Text>{formatEuro(month.billed_cost)}</Text>
                  {month.billed_strategy && <Tag style={{ margin: 0 }}>{BILLED_TITLES[month.billed_strategy]}</Tag>}
                </Flex>
              ),
            },
          ]}
          summary={() => (
            <Table.Summary>
              <Table.Summary.Row>
                <Table.Summary.Cell index={0}>
                  <Text strong>Total</Text>
                </Table.Summary.Cell>
                <Table.Summary.Cell index={1} align="right">
                  <Text strong>{formatKwh(totals.energy_kwh, 1)}</Text>
                </Table.Summary.Cell>
                <Table.Summary.Cell index={2} align="right">
                  <Text strong>{formatEuro(totals.normaal_dal_cost)}</Text>
                </Table.Summary.Cell>
                <Table.Summary.Cell index={3} align="right">
                  <Text strong>{formatEuro(totals.day_ahead_cost)}</Text>
                </Table.Summary.Cell>
                <Table.Summary.Cell index={4} align="right">
                  <Text strong type={difference <= 0 ? "success" : "danger"}>
                    {formatDifference(difference)}
                  </Text>
                </Table.Summary.Cell>
                <Table.Summary.Cell index={5} align="right">
                  <Text strong>{formatEuro(totals.billed_cost)}</Text>
                </Table.Summary.Cell>
              </Table.Summary.Row>
            </Table.Summary>
          )}
        />
      </Card>
      <Text type="secondary">
        Difference is day ahead minus normaal and dal: a minus sign means day ahead is cheaper. Billed is what the charge reports show, with
        each day priced by the strategy that was in force then.
      </Text>
    </Flex>
  );
};

export default Analysis;
