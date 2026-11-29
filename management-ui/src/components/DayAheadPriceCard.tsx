import { useEffect, useMemo, useState } from "react";
import { App, Card, Empty, Flex, Spin, Tag, Typography } from "antd";
import { Column, Line } from "@ant-design/charts";
import { LineChartOutlined } from "@ant-design/icons";
import dayjs from "dayjs";
import { getNext24HourPrices, type DayAheadPrices } from "../services/dayAheadPriceService";
import { useThemeMode } from "../theme/themeContext";
import { parseUtc } from "../utils/dates";
import { formatNumber } from "../utils/format";

const { Text } = Typography;

// The day-ahead prices of tomorrow are published around midday, so a quarter hour is a fine refresh.
const REFRESH_MS = 15 * 60 * 1000;

interface ChartPoint {
  time: string;
  /** The total price in cents per kWh: net price, energy tax and VAT. */
  price: number;
  net: number;
  energyTax: number;
  vat: number;
  /** The power the plan gives this period, 0 where nothing is planned. */
  power: number;
}

const localTime = (utc: string) => dayjs(parseUtc(utc)).format("HH:mm");

const DayAheadPriceCard: React.FC = () => {
  const { message } = App.useApp();
  const { isDark } = useThemeMode();
  const [loading, setLoading] = useState(true);
  const [prices, setPrices] = useState<DayAheadPrices | null>(null);

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      try {
        const next = await getNext24HourPrices();
        if (!cancelled) setPrices(next);
      } catch (error) {
        console.error("Failed to load the day-ahead prices:", error);
        if (!cancelled) message.error("Failed to load the day-ahead prices.");
      } finally {
        if (!cancelled) setLoading(false);
      }
    };

    load();
    const interval = setInterval(load, REFRESH_MS);
    return () => {
      cancelled = true;
      clearInterval(interval);
    };
  }, [message]);

  const points: ChartPoint[] = useMemo(
    () =>
      (prices?.periods ?? []).map((period) => ({
        time: localTime(period.starts_at),
        price: period.total_price_eur_kwh * 100,
        net: period.net_price_eur_kwh * 100,
        energyTax: period.energy_tax_eur_kwh * 100,
        vat: period.vat_eur_kwh * 100,
        power: period.planned_power_kw ?? 0,
      })),
    [prices]
  );

  if (loading) {
    return (
      <Card title={<CardTitle />}>
        <Flex justify="center" style={{ padding: 48 }}>
          <Spin />
        </Flex>
      </Card>
    );
  }

  if (!prices || points.length === 0) {
    return (
      <Card title={<CardTitle />}>
        <Empty description="No day-ahead prices stored yet" />
      </Card>
    );
  }

  const cheapest = points.reduce((best, point) => (point.price < best.price ? point : best));
  const priciest = points.reduce((best, point) => (point.price > best.price ? point : best));
  const planned = prices.price_type === "day_ahead_15min" && prices.planned_kwh !== null;
  const deadline = prices.deadline ? localTime(prices.deadline) : null;
  const pricesEnd = prices.prices_until ? parseUtc(prices.prices_until) : null;
  const windowEnd = parseUtc(prices.window_end);
  const pricesPartial = pricesEnd !== null && pricesEnd < windowEnd;

  return (
    <Card title={<CardTitle />} extra={<PriceTypeTag priceType={prices.price_type} />}>
      <Flex vertical gap={12}>
        <Text type="secondary">
          Cheapest {formatNumber(cheapest.price, 2)} ct/kWh at {cheapest.time}, most expensive {formatNumber(priciest.price, 2)} ct/kWh at{" "}
          {priciest.time}. Total price: net price, energy tax and VAT.
        </Text>
        <Text>
          Now: net {formatNumber(points[0].net, 2)} + energy tax {formatNumber(points[0].energyTax, 2)} + VAT {formatNumber(points[0].vat, 2)} ={" "}
          <Text strong>{formatNumber(points[0].price, 2)} ct/kWh</Text>
        </Text>

        {planned && deadline && (
          <Flex align="center" gap={8} wrap>
            <Text>
              Planned {formatNumber(prices.planned_kwh ?? 0)} of {formatNumber(prices.target_kwh)} kWh before {deadline}
              {prices.max_power_kw !== null && ` at up to ${formatNumber(prices.max_power_kw, 2)} kW`}.
            </Text>
            {prices.feasible === true && <Tag color="success">On target</Tag>}
            {prices.feasible === false && <Tag color="error">Target not reachable before {deadline}</Tag>}
            {prices.feasible === null && <Tag color="processing">Plan partial until the prices are known</Tag>}
          </Flex>
        )}

        {pricesPartial && pricesEnd && (
          <Text type="secondary">Prices are known until {dayjs(pricesEnd).format("HH:mm")}. Later prices are published around midday.</Text>
        )}

        <Line
          data={points}
          xField="time"
          yField="price"
          height={260}
          autoFit
          theme={isDark ? "classicDark" : "classic"}
          axis={{
            x: { title: false, labelAutoHide: true },
            y: { title: "ct/kWh", labelFormatter: (value: number) => formatNumber(value, 0) },
          }}
          tooltip={{
            items: [
              (datum: ChartPoint) => ({ name: `${datum.time} total`, value: `${formatNumber(datum.price, 2)} ct/kWh` }),
              (datum: ChartPoint) => ({ name: "net price", value: `${formatNumber(datum.net, 2)} ct/kWh` }),
              (datum: ChartPoint) => ({ name: "energy tax", value: `${formatNumber(datum.energyTax, 2)} ct/kWh` }),
              (datum: ChartPoint) => ({ name: "VAT", value: `${formatNumber(datum.vat, 2)} ct/kWh` }),
            ],
          }}
        />

        {planned && (
          <Column
            data={points.map(({ time, power }) => ({ time, power }))}
            xField="time"
            yField="power"
            height={160}
            autoFit
            theme={isDark ? "classicDark" : "classic"}
            axis={{
              x: { title: false, labelAutoHide: true },
              y: { title: "kW", labelFormatter: (value: number) => formatNumber(value, 1) },
            }}
            tooltip={{ items: [(datum: { time: string; power: number }) => ({ name: datum.time, value: `${formatNumber(datum.power, 2)} kW` })] }}
          />
        )}
      </Flex>
    </Card>
  );
};

const CardTitle: React.FC = () => (
  <span>
    <LineChartOutlined style={{ marginRight: 8 }} />
    Day-ahead prices, next 24 hours
  </span>
);

const PriceTypeTag: React.FC<{ priceType: DayAheadPrices["price_type"] }> = ({ priceType }) =>
  priceType === "day_ahead_15min" ? <Tag color="blue">Day ahead 15 min</Tag> : <Tag>Normaal and dal</Tag>;

export default DayAheadPriceCard;
