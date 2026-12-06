import { useEffect, useState } from "react";
import { App, Button, Card, Flex, Form, InputNumber, Spin } from "antd";
import { CarOutlined } from "@ant-design/icons";
import { getSettings, updateSettings } from "../services/settingsService";

interface FormValues {
  petrol_price_eur_liter: number;
}

const PetrolPriceCard: React.FC = () => {
  const { message } = App.useApp();
  const [form] = Form.useForm<FormValues>();
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    let cancelled = false;
    getSettings()
      .then((settings) => {
        if (!cancelled) form.setFieldsValue({ petrol_price_eur_liter: settings.petrol_price_eur_liter });
      })
      .catch((error) => {
        console.error("Failed to load the settings:", error);
        if (!cancelled) message.error("Failed to load the petrol price.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [form, message]);

  const handleSave = async () => {
    let values: FormValues;
    try {
      values = await form.validateFields();
    } catch {
      return;
    }
    setSaving(true);
    try {
      const saved = await updateSettings({ petrol_price_eur_liter: Number(values.petrol_price_eur_liter) });
      form.setFieldsValue({ petrol_price_eur_liter: saved.petrol_price_eur_liter });
      message.success("Petrol price saved");
    } catch (error) {
      console.error("Error saving the settings:", error);
      message.error(error instanceof Error ? error.message : "An error occurred while saving the petrol price.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Card
      title={
        <span>
          <CarOutlined style={{ marginRight: 8 }} />
          Petrol price
        </span>
      }
    >
      {loading ? (
        <Flex justify="center" style={{ padding: 32 }}>
          <Spin />
        </Flex>
      ) : (
        <Form form={form} name="petrol_price" layout="vertical" style={{ maxWidth: 560 }}>
          <Form.Item
            name="petrol_price_eur_liter"
            label="Petrol price per liter"
            extra="Residents see what the energy they charged would have cost in a petrol car."
            rules={[
              { required: true, message: "Please enter the petrol price" },
              { validator: (_, value: number | null) => (value && value > 0 ? Promise.resolve() : Promise.reject(new Error("Price must be positive"))) },
            ]}
          >
            <InputNumber min={0} step={0.01} precision={2} prefix="€" addonAfter="/ L" style={{ width: 200 }} />
          </Form.Item>
          <Button type="primary" loading={saving} onClick={handleSave}>
            Save petrol price
          </Button>
        </Form>
      )}
    </Card>
  );
};

export default PetrolPriceCard;
