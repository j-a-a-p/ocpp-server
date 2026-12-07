import { useEffect, useState } from "react";
import { App, Button, Card, Flex, Form, InputNumber, Spin, Typography } from "antd";
import { EnvironmentOutlined } from "@ant-design/icons";
import { getSettings, updateSettings } from "../services/settingsService";

interface FormValues {
  latitude: number | null;
  longitude: number | null;
}

/** Where the chargers are. The sunshine charging profile follows the sun at this place. */
const SunshineLocationCard: React.FC = () => {
  const { message } = App.useApp();
  const [form] = Form.useForm<FormValues>();
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [hasLocation, setHasLocation] = useState(false);

  useEffect(() => {
    let cancelled = false;
    getSettings()
      .then((settings) => {
        if (cancelled) return;
        form.setFieldsValue({ latitude: settings.latitude, longitude: settings.longitude });
        setHasLocation(settings.latitude !== null && settings.longitude !== null);
      })
      .catch((error) => {
        console.error("Failed to load the settings:", error);
        if (!cancelled) message.error("Failed to load the location.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [form, message]);

  const save = async (location: FormValues, success: string) => {
    setSaving(true);
    try {
      const saved = await updateSettings(location);
      form.setFieldsValue({ latitude: saved.latitude, longitude: saved.longitude });
      setHasLocation(saved.latitude !== null && saved.longitude !== null);
      message.success(success);
    } catch (error) {
      console.error("Error saving the settings:", error);
      message.error(error instanceof Error ? error.message : "An error occurred while saving the location.");
    } finally {
      setSaving(false);
    }
  };

  const handleSave = async () => {
    let values: FormValues;
    try {
      values = await form.validateFields();
    } catch {
      return;
    }
    await save({ latitude: Number(values.latitude), longitude: Number(values.longitude) }, "Location saved");
  };

  const handleRemove = async () => {
    await save({ latitude: null, longitude: null }, "Location removed");
  };

  return (
    <Card
      title={
        <span>
          <EnvironmentOutlined style={{ marginRight: 8 }} />
          Location
        </span>
      }
    >
      {loading ? (
        <Flex justify="center" style={{ padding: 32 }}>
          <Spin />
        </Flex>
      ) : (
        <Form form={form} name="location" layout="vertical" style={{ maxWidth: 560 }}>
          <Typography.Paragraph type="secondary">
            Where the chargers are. Residents can only choose the sunshine charging profile when the location is set.
            It follows the strength of the sun there, so around noon it is at full power when the sky is clear. The
            forecast comes from Open-Meteo.
          </Typography.Paragraph>
          <Flex gap={16} wrap>
            <Form.Item
              name="latitude"
              label="Latitude"
              extra="Between -90 and 90, for example 52.37"
              rules={[{ required: true, message: "Please enter the latitude" }]}
              style={{ flex: 1, minWidth: 180 }}
            >
              <InputNumber min={-90} max={90} step={0.01} precision={4} style={{ width: "100%" }} />
            </Form.Item>
            <Form.Item
              name="longitude"
              label="Longitude"
              extra="Between -180 and 180, for example 4.89"
              rules={[{ required: true, message: "Please enter the longitude" }]}
              style={{ flex: 1, minWidth: 180 }}
            >
              <InputNumber min={-180} max={180} step={0.01} precision={4} style={{ width: "100%" }} />
            </Form.Item>
          </Flex>
          <Flex gap={8}>
            <Button type="primary" loading={saving} onClick={handleSave}>
              Save location
            </Button>
            {hasLocation && (
              <Button disabled={saving} onClick={handleRemove}>
                Remove location
              </Button>
            )}
          </Flex>
        </Form>
      )}
    </Card>
  );
};

export default SunshineLocationCard;
