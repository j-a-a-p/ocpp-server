import { useEffect, useState } from "react";
import { Card, Table, Tag, Typography } from "antd";
import { BarChartOutlined } from "@ant-design/icons";
import dayjs from "dayjs";
import { chargingCostService, type Price } from "../services/chargingCostService";
import { getNext24HourPrices, type DayAheadPeriod } from "../services/dayAheadPriceService";
import { parseUtc } from "../utils/dates";
import { formatEuro, formatNumber } from "../utils/format";

interface ComparisonRow {
  key: string;
  label: string;
  /** Which price applies: the tariff in force now, or the day-ahead period that is running now. */
  applies: string;
  net: number;
  energyTax: number;
  vat: number;
  vatPercent: number;
  total: number;
}

const fromTariff = (price: Price, label: string): ComparisonRow => ({
  key: price.price_type,
  label,
  applies: "In force now",
  net: price.net_price_eur_kwh,
  energyTax: price.energy_tax_eur_kwh,
  vat: price.vat_eur_kwh,
  vatPercent: price.vat_percent,
  total: price.total_price_eur_kwh,
});

const fromPeriod = (period: DayAheadPeriod): ComparisonRow => ({
  key: "day_ahead_15min",
  label: "Day ahead 15 min",
  applies: `Period of ${dayjs(parseUtc(period.starts_at)).format("HH:mm")}`,
  net: period.net_price_eur_kwh,
  energyTax: period.energy_tax_eur_kwh,
  vat: period.vat_eur_kwh,
  vatPercent: period.vat_percent,
  total: period.total_price_eur_kwh,
});

/** Every price type split the same way, so they can be compared like for like: net price, energy tax, VAT, total. */
const PriceComparisonCard: React.FC = () => {
  const [rows, setRows] = useState<ComparisonRow[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    Promise.allSettled([chargingCostService.getActiveChargingCost(), getNext24HourPrices()]).then(([active, dayAhead]) => {
      if (cancelled) return;
      const next: ComparisonRow[] = [];
      if (active.status === "fulfilled") {
        next.push(fromTariff(active.value.normaal, "Normaal"), fromTariff(active.value.dal, "Dal"));
      }
      if (dayAhead.status === "fulfilled" && dayAhead.value.periods.length > 0) {
        next.push(fromPeriod(dayAhead.value.periods[0]));
      }
      setRows(next);
      setLoading(false);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  const money = (value: number) => <Typography.Text>{formatEuro(value, 4)}</Typography.Text>;

  const columns = [
    {
      title: "Price type",
      dataIndex: "label",
      key: "label",
      render: (label: string, row: ComparisonRow) => (
        <span>
          <Typography.Text strong>{label}</Typography.Text> <Tag>{row.applies}</Tag>
        </span>
      ),
    },
    { title: "Net price", dataIndex: "net", key: "net", render: money },
    { title: "Energy tax", dataIndex: "energyTax", key: "energyTax", render: money },
    {
      title: "VAT",
      dataIndex: "vat",
      key: "vat",
      render: (vat: number, row: ComparisonRow) => (
        <Typography.Text>
          {formatEuro(vat, 4)} ({formatNumber(row.vatPercent, 0)}%)
        </Typography.Text>
      ),
    },
    {
      title: "Total per kWh",
      dataIndex: "total",
      key: "total",
      render: (total: number) => <Typography.Text strong>{formatEuro(total, 4)}</Typography.Text>,
    },
  ];

  return (
    <Card
      title={
        <span>
          <BarChartOutlined style={{ marginRight: 8 }} />
          Price comparison
        </span>
      }
      styles={{ body: { padding: 0 } }}
    >
      <Table columns={columns} dataSource={rows} loading={loading} rowKey="key" pagination={false} scroll={{ x: "max-content" }} />
      <Typography.Paragraph type="secondary" style={{ margin: 0, padding: "12px 16px" }}>
        The net price excludes energy tax and VAT, so the price types can be compared like for like. It is calculated from the total price.
      </Typography.Paragraph>
    </Card>
  );
};

export default PriceComparisonCard;
