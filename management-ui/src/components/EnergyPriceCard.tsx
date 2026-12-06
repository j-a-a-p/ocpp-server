import { useEffect, useState } from "react";
import { App, Button, Card, Divider, Flex, Form, InputNumber, Radio, Spin, TimePicker, Typography } from "antd";
import { ThunderboltOutlined } from "@ant-design/icons";
import dayjs, { type Dayjs } from "dayjs";
import { getEnergyPrice, updateEnergyPrice, type EnergyPrice, type EnergyPriceType, type EnergyPriceUpdate } from "../services/energyPriceService";
import { allInPriceEurKwh, vatEurKwh } from "../utils/price";
import { formatEuro, formatNumber } from "../utils/format";

const { Text } = Typography;

const EXAMPLE_MARKET_EUR_MWH = 150;

interface FormValues {
  price_type: EnergyPriceType;
  energy_target_kwh: number;
  deadline_time: Dayjs;
  markup_eur_kwh: number;
  energy_tax_eur_kwh: number;
  vat_percent: number;
  example_market_eur_mwh: number;
}

const toForm = (settings: EnergyPrice): FormValues => ({
  price_type: settings.price_type,
  energy_target_kwh: settings.energy_target_kwh,
  deadline_time: dayjs(settings.deadline_time, "HH:mm"),
  markup_eur_kwh: settings.markup_eur_kwh,
  energy_tax_eur_kwh: settings.energy_tax_eur_kwh,
  vat_percent: settings.vat_percent,
  example_market_eur_mwh: EXAMPLE_MARKET_EUR_MWH,
});

const required = (message: string) => [{ required: true, message }];

interface Props {
  /** Price types that management switched off: they cannot be chosen. */
  disabledTypes?: EnergyPriceType[];
  /** Called after the energy price was saved, so the pricing strategy in use can be shown again. */
  onSaved?: () => void;
}

const EnergyPriceCard: React.FC<Props> = ({ disabledTypes = [], onSaved }) => {
  const { message } = App.useApp();
  const [form] = Form.useForm<FormValues>();
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [maxPowerKw, setMaxPowerKw] = useState<number | null>(null);

  const priceType = Form.useWatch("price_type", form);
  const components = {
    markup_eur_kwh: Form.useWatch("markup_eur_kwh", form) ?? 0,
    energy_tax_eur_kwh: Form.useWatch("energy_tax_eur_kwh", form) ?? 0,
    vat_percent: Form.useWatch("vat_percent", form) ?? 0,
  };
  const exampleMarket = Form.useWatch("example_market_eur_mwh", form) ?? 0;
  const exampleMarketKwh = exampleMarket / 1000;
  const exampleNet = exampleMarketKwh + components.markup_eur_kwh;
  const exampleTotal = allInPriceEurKwh(exampleMarket, components);
  const exampleVat = vatEurKwh(exampleTotal, components.vat_percent);

  useEffect(() => {
    let cancelled = false;
    getEnergyPrice()
      .then((current) => {
        if (cancelled) return;
        form.setFieldsValue(toForm(current));
        setMaxPowerKw(current.max_power_kw);
      })
      .catch((error) => {
        console.error("Failed to load the energy price:", error);
        if (!cancelled) message.error("Failed to load the energy price.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [form, message]);

  const handleSave = async () => {
    try {
      // Only the fields on screen are validated. The others (the day ahead fields while the normaal and dal
      // tariffs are chosen) keep their values, so all the settings are sent.
      await form.validateFields();
    } catch {
      return;
    }
    const values = form.getFieldsValue(true) as FormValues;
    const update: EnergyPriceUpdate = {
      price_type: values.price_type,
      energy_target_kwh: Number(values.energy_target_kwh),
      deadline_time: values.deadline_time.format("HH:mm"),
      markup_eur_kwh: Number(values.markup_eur_kwh),
      energy_tax_eur_kwh: Number(values.energy_tax_eur_kwh),
      vat_percent: Number(values.vat_percent),
    };
    setSaving(true);
    try {
      const saved = await updateEnergyPrice(update);
      form.setFieldsValue(toForm(saved));
      setMaxPowerKw(saved.max_power_kw);
      message.success("Energy price saved");
      onSaved?.();
    } catch (error) {
      console.error("Error saving the energy price:", error);
      message.error(error instanceof Error ? error.message : "An error occurred while saving the energy price.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Card
      title={
        <span>
          <ThunderboltOutlined style={{ marginRight: 8 }} />
          Energy price
        </span>
      }
    >
      {loading ? (
        <Flex justify="center" style={{ padding: 32 }}>
          <Spin />
        </Flex>
      ) : (
        <Form form={form} name="energy_price" layout="vertical" style={{ maxWidth: 560 }}>
          <Form.Item name="price_type" label="Price type" rules={required("Please choose a price type")}>
            <Radio.Group>
              <Radio.Button value="normaal_dal" disabled={disabledTypes.includes("normaal_dal")}>
                Normaal and dal
              </Radio.Button>
              <Radio.Button value="day_ahead_15min" disabled={disabledTypes.includes("day_ahead_15min")}>
                Day ahead 15 min
              </Radio.Button>
            </Radio.Group>
          </Form.Item>

          {priceType === "day_ahead_15min" && (
            <Flex gap={16} wrap>
              <Form.Item
                name="energy_target_kwh"
                label="Energy ready by the deadline"
                rules={required("Please enter the energy")}
                extra="Filled in the cheapest 15-minute periods before the deadline."
                style={{ flex: 1, minWidth: 200 }}
              >
                <InputNumber min={0} step={0.5} precision={2} addonAfter="kWh" style={{ width: "100%" }} />
              </Form.Item>
              <Form.Item name="deadline_time" label="Deadline" rules={required("Please choose the deadline")} style={{ flex: 1, minWidth: 160 }}>
                <TimePicker format="HH:mm" minuteStep={15} needConfirm={false} style={{ width: "100%" }} />
              </Form.Item>
            </Flex>
          )}

          <Text type="secondary">
            Maximum charging power:{" "}
            {maxPowerKw === null ? "not reported by a station yet" : `${formatNumber(maxPowerKw, 2)} kW (reported by the station)`}
          </Text>

          <Divider titlePlacement="start" plain>
            Day ahead 15 min: added to the market price
          </Divider>

          <Flex gap={16} wrap>
            <Form.Item name="markup_eur_kwh" label="Supplier margin" rules={required("Please enter the margin")} extra="Part of the net price." style={{ flex: 1, minWidth: 180 }}>
              <InputNumber min={0} step={0.0001} precision={4} prefix="€" addonAfter="/ kWh" style={{ width: "100%" }} />
            </Form.Item>
            <Form.Item name="energy_tax_eur_kwh" label="Energy tax" rules={required("Please enter the energy tax")} extra="Excluding VAT." style={{ flex: 1, minWidth: 180 }}>
              <InputNumber min={0} step={0.0001} precision={4} prefix="€" addonAfter="/ kWh" style={{ width: "100%" }} />
            </Form.Item>
          </Flex>
          <Form.Item name="vat_percent" label="VAT" rules={required("Please enter the VAT")} extra="Added on top of the net price plus the energy tax.">
            <InputNumber min={0} max={100} step={1} precision={0} addonAfter="%" style={{ width: 160 }} />
          </Form.Item>

          <Divider titlePlacement="start" plain>
            What a kWh really costs
          </Divider>
          <Form.Item name="example_market_eur_mwh" label="Example market price" style={{ marginBottom: 8 }}>
            <InputNumber min={-1000} step={1} precision={2} addonAfter="€ / MWh" style={{ width: 200 }} />
          </Form.Item>
          <Flex vertical gap={4} style={{ marginBottom: 16 }}>
            <Text>Market price: {formatEuro(exampleMarketKwh, 4)} / kWh</Text>
            <Text>+ supplier margin: {formatEuro(components.markup_eur_kwh, 4)}</Text>
            <Text strong>Net price: {formatEuro(exampleNet, 4)}</Text>
            <Text>+ energy tax: {formatEuro(components.energy_tax_eur_kwh, 4)}</Text>
            <Text>
              + VAT {formatNumber(components.vat_percent, 0)}%: {formatEuro(exampleVat, 4)}
            </Text>
            <Text strong>Price you pay: {formatEuro(exampleTotal, 4)} / kWh</Text>
          </Flex>

          <Button type="primary" loading={saving} onClick={handleSave}>
            Save energy price
          </Button>
        </Form>
      )}
    </Card>
  );
};

export default EnergyPriceCard;
