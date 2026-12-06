import { useEffect, useState } from "react";
import { App, Button, Card, DatePicker, Flex, Form, InputNumber, Modal, Table, Tag, Typography } from "antd";
import { EuroOutlined, PlusOutlined } from "@ant-design/icons";
import { chargingCostService, Price, ChargingCostCreate } from "./services/chargingCostService";
import DevicesCard from "./components/DevicesCard";
import EnergyPriceCard from "./components/EnergyPriceCard";
import PetrolPriceCard from "./components/PetrolPriceCard";
import PriceComparisonCard from "./components/PriceComparisonCard";
import PricingStrategiesCard from "./components/PricingStrategiesCard";
import type { EnergyPriceType } from "./services/energyPriceService";
import dayjs from "dayjs";
import { parseUtc } from "./utils/dates";
import { formatEuro, formatNumber } from "./utils/format";
import { netPriceEurKwh } from "./utils/price";

const TARIFF_LABELS: Record<Price["price_type"], string> = { normaal: "Normaal", dal: "Dal" };

// A price has no start date of its own: it starts the day after the price before it ends. The price without
// an end date is therefore a future price when the latest end date of the other prices of its type is today or later.
const isFuturePrice = (price: Price, prices: Price[]): boolean => {
  if (price.end_date !== null) return false;
  const endDates = prices
    .filter((other) => other.id !== price.id && other.price_type === price.price_type && other.end_date)
    .map((other) => dayjs(other.end_date));
  if (endDates.length === 0) return false;
  const latestEnd = endDates.reduce((latest, end) => (end.isAfter(latest) ? end : latest));
  return !latestEnd.isBefore(dayjs().startOf("day"));
};

const positive = (_: unknown, value: number | null) =>
  value && value > 0 ? Promise.resolve() : Promise.reject(new Error("Price must be positive"));

const Settings: React.FC = () => {
  const { message } = App.useApp();
  const [prices, setPrices] = useState<Price[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [isModalOpen, setIsModalOpen] = useState<boolean>(false);
  const [form] = Form.useForm();
  // The pricing strategies that are switched off cannot be chosen in the energy price. The version makes the
  // strategies card read again after the energy price was saved, since that can change the strategy in use.
  const [disabledTypes, setDisabledTypes] = useState<EnergyPriceType[]>([]);
  const [strategiesVersion, setStrategiesVersion] = useState(0);

  const normaalTotal = Form.useWatch("kwh_price", form);
  const dalTotal = Form.useWatch("kwh_price_dal", form);
  const energyTax = Form.useWatch("energy_tax_eur_kwh", form) ?? 0;
  const vatPercent = Form.useWatch("vat_percent", form) ?? 0;
  const netOf = (total: number | null | undefined) => (total ? netPriceEurKwh(Number(total), Number(energyTax), Number(vatPercent)) : null);

  const fetchPrices = async () => {
    try {
      setPrices(await chargingCostService.getAllChargingCosts());
    } catch (error) {
      console.error("Failed to load charging costs:", error);
      message.error("Failed to load charging costs.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchPrices();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const showModal = () => {
    form.resetFields();
    setIsModalOpen(true);
  };

  const handleOk = async () => {
    try {
      const values = await form.validateFields();
      const newCost: ChargingCostCreate = {
        kwh_price: Number(values.kwh_price),
        kwh_price_dal: Number(values.kwh_price_dal),
        start_date: values.start_date.format("YYYY-MM-DD"),
        energy_tax_eur_kwh: Number(values.energy_tax_eur_kwh),
        vat_percent: Number(values.vat_percent),
      };
      await chargingCostService.createChargingCost(newCost);
      message.success("Charging cost added");
      setIsModalOpen(false);
      fetchPrices();
    } catch (error) {
      if (error && typeof error === "object" && "errorFields" in error) return;
      console.error("Error creating charging cost:", error);
      message.error(error instanceof Error ? error.message : "An error occurred while creating charging cost.");
    }
  };

  const columns = [
    {
      title: "Price type",
      dataIndex: "price_type",
      key: "price_type",
      render: (type: Price["price_type"]) => <Typography.Text strong>{TARIFF_LABELS[type]}</Typography.Text>,
    },
    {
      title: "Net price per kWh",
      dataIndex: "net_price_eur_kwh",
      key: "net_price_eur_kwh",
      render: (net: number) => <Typography.Text>{formatEuro(net, 4)}</Typography.Text>,
    },
    {
      title: "Energy tax per kWh",
      dataIndex: "energy_tax_eur_kwh",
      key: "energy_tax_eur_kwh",
      render: (tax: number) => <Typography.Text>{formatEuro(tax, 4)}</Typography.Text>,
    },
    {
      title: "VAT per kWh",
      dataIndex: "vat_eur_kwh",
      key: "vat_eur_kwh",
      render: (vat: number, price: Price) => (
        <Typography.Text>
          {formatEuro(vat, 4)} ({formatNumber(price.vat_percent, 0)}%)
        </Typography.Text>
      ),
    },
    {
      title: "Total per kWh",
      dataIndex: "total_price_eur_kwh",
      key: "total_price_eur_kwh",
      render: (total: number) => <Typography.Text strong>{formatEuro(total, 4)}</Typography.Text>,
    },
    {
      title: "Valid until",
      dataIndex: "end_date",
      key: "end_date",
      render: (endDate: string | null, price: Price) => {
        if (endDate) return dayjs(endDate).format("YYYY-MM-DD");
        if (isFuturePrice(price, prices)) return <Tag color="processing">Future price</Tag>;
        return <Tag color="success">Current</Tag>;
      },
    },
    {
      title: "Created",
      dataIndex: "created",
      key: "created",
      render: (created: string) => dayjs(parseUtc(created)).format("YYYY-MM-DD HH:mm"),
    },
  ];

  const normaalNet = netOf(normaalTotal);
  const dalNet = netOf(dalTotal);

  return (
    <Flex vertical gap={16}>
    <Card
      title={
        <span>
          <EuroOutlined style={{ marginRight: 8 }} />
          Charging costs
        </span>
      }
      extra={
        <Button type="primary" icon={<PlusOutlined />} onClick={showModal}>
          New price
        </Button>
      }
      styles={{ body: { padding: 0 } }}
    >
      <Table
        columns={columns}
        dataSource={prices}
        loading={loading}
        rowKey="id"
        scroll={{ x: "max-content" }}
        pagination={{ pageSize: 10, hideOnSinglePage: true, style: { padding: "0 16px" } }}
      />

      <Modal
        title="New charging cost"
        open={isModalOpen}
        onOk={handleOk}
        onCancel={() => setIsModalOpen(false)}
        okText="Add price"
        forceRender
      >
        <Form form={form} name="new_charging_cost" layout="vertical" initialValues={{ energy_tax_eur_kwh: 0, vat_percent: 21 }}>
          <Form.Item
            name="kwh_price"
            label="Normaal price per kWh"
            extra="Including energy tax and VAT. Weekdays from 07:00 to 21:00."
            rules={[{ required: true, message: "Please enter kWh price" }, { validator: positive }]}
          >
            <InputNumber prefix="€" min={0} step={0.0001} precision={4} placeholder="0.3000" style={{ width: "100%" }} />
          </Form.Item>

          <Form.Item
            name="kwh_price_dal"
            label="Dal price per kWh"
            extra="Including energy tax and VAT. The weekend and every day from 21:00 to 07:00."
            rules={[{ required: true, message: "Please enter dal kWh price" }, { validator: positive }]}
          >
            <InputNumber prefix="€" min={0} step={0.0001} precision={4} placeholder="0.2900" style={{ width: "100%" }} />
          </Form.Item>

          <Flex gap={16} wrap>
            <Form.Item
              name="energy_tax_eur_kwh"
              label="Energy tax per kWh"
              extra="In both prices, excluding VAT."
              rules={[{ required: true, message: "Please enter the energy tax" }]}
              style={{ flex: 1, minWidth: 180 }}
            >
              <InputNumber prefix="€" min={0} step={0.0001} precision={4} style={{ width: "100%" }} />
            </Form.Item>
            <Form.Item
              name="vat_percent"
              label="VAT"
              extra="In both prices."
              rules={[{ required: true, message: "Please enter the VAT" }]}
              style={{ flex: 1, minWidth: 140 }}
            >
              <InputNumber min={0} max={100} step={1} precision={0} addonAfter="%" style={{ width: "100%" }} />
            </Form.Item>
          </Flex>

          <Flex vertical gap={4} style={{ marginBottom: 16 }}>
            <Typography.Text type="secondary">Net price, excluding energy tax and VAT (calculated):</Typography.Text>
            <Typography.Text>Normaal: {normaalNet === null ? "-" : `${formatEuro(normaalNet, 4)} / kWh`}</Typography.Text>
            <Typography.Text>Dal: {dalNet === null ? "-" : `${formatEuro(dalNet, 4)} / kWh`}</Typography.Text>
          </Flex>

          <Form.Item
            name="start_date"
            label="Start date"
            rules={[{ required: true, message: "Please select start date" }]}
            extra="The start date cannot be earlier than the last known end date (if any)."
          >
            <DatePicker style={{ width: "100%" }} placeholder="Select start date" />
          </Form.Item>
        </Form>
      </Modal>
    </Card>
    <PriceComparisonCard />
    <PricingStrategiesCard
      refreshKey={strategiesVersion}
      onChange={(strategies) => setDisabledTypes(strategies.filter((strategy) => !strategy.enabled).map((strategy) => strategy.code))}
    />
    <EnergyPriceCard disabledTypes={disabledTypes} onSaved={() => setStrategiesVersion((version) => version + 1)} />
    <PetrolPriceCard />
    <DevicesCard />
    </Flex>
  );
};

export default Settings;
