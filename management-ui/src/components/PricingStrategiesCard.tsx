import { useCallback, useEffect, useState } from "react";
import { App, Button, Card, DatePicker, Divider, Flex, Form, List, Popconfirm, Select, Spin, Switch, Table, Tag, Tooltip, Typography } from "antd";
import { BranchesOutlined } from "@ant-design/icons";
import dayjs, { type Dayjs } from "dayjs";
import type { EnergyPriceType } from "../services/energyPriceService";
import {
  cancelStrategySwitch,
  getPricingStrategies,
  getStrategySchedule,
  scheduleStrategySwitch,
  setPricingStrategyEnabled,
  type PricingStrategy,
  type StrategySwitch,
  type SwitchStatus,
} from "../services/pricingStrategyService";

const { Text } = Typography;

const STRATEGY_LABELS: Record<EnergyPriceType, { title: string; description: string }> = {
  normaal_dal: {
    title: "Normaal and dal",
    description: "Fixed tariffs: normaal on weekdays from 07:00 to 21:00, dal in the weekend and at night.",
  },
  day_ahead_15min: {
    title: "Day ahead 15 min",
    description: "The market price per 15 minutes plus supplier margin, energy tax and VAT. Charging is planned in the cheapest periods.",
  },
};

const STATUS_TAGS: Record<SwitchStatus, { label: string; color?: string }> = {
  scheduled: { label: "Scheduled", color: "processing" },
  current: { label: "In use", color: "success" },
  past: { label: "Past" },
};

// The first row of the schedule starts on 2000-01-01: it is what applied before any switch was made.
const FIRST_START = "2000-01-01";

interface SwitchValues {
  strategy: EnergyPriceType;
  start_date: Dayjs;
}

const PricingStrategiesCard: React.FC = () => {
  const { message } = App.useApp();
  const [form] = Form.useForm<SwitchValues>();
  const [strategies, setStrategies] = useState<PricingStrategy[]>([]);
  const [schedule, setSchedule] = useState<StrategySwitch[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState<EnergyPriceType | null>(null);
  const [scheduling, setScheduling] = useState(false);

  const load = useCallback(async () => {
    const [loadedStrategies, loadedSchedule] = await Promise.all([getPricingStrategies(), getStrategySchedule()]);
    setStrategies(loadedStrategies);
    setSchedule(loadedSchedule);
  }, []);

  useEffect(() => {
    let cancelled = false;
    load()
      .catch((error) => {
        console.error("Failed to load the pricing strategies:", error);
        if (!cancelled) message.error("Failed to load the pricing strategies.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [load, message]);

  const reload = async () => {
    try {
      await load();
    } catch (error) {
      console.error("Failed to load the pricing strategies:", error);
      message.error("Failed to load the pricing strategies.");
    }
  };

  const handleToggle = async (strategy: PricingStrategy, enabled: boolean) => {
    setSaving(strategy.code);
    try {
      await setPricingStrategyEnabled(strategy.code, enabled);
      message.success(`${STRATEGY_LABELS[strategy.code].title} ${enabled ? "activated" : "deactivated"}`);
      await reload();
    } catch (error) {
      console.error("Error saving the pricing strategy:", error);
      message.error(error instanceof Error ? error.message : "An error occurred while saving the pricing strategy.");
    } finally {
      setSaving(null);
    }
  };

  const handleSchedule = async () => {
    let values: SwitchValues;
    try {
      values = await form.validateFields();
    } catch {
      return;
    }
    setScheduling(true);
    try {
      const startDate = values.start_date.format("YYYY-MM-DD");
      await scheduleStrategySwitch(values.strategy, startDate);
      message.success(`${STRATEGY_LABELS[values.strategy].title} scheduled from ${startDate}`);
      form.resetFields();
      await reload();
    } catch (error) {
      console.error("Error scheduling the switch:", error);
      message.error(error instanceof Error ? error.message : "An error occurred while scheduling the switch.");
    } finally {
      setScheduling(false);
    }
  };

  const handleCancel = async (row: StrategySwitch) => {
    try {
      await cancelStrategySwitch(row.id);
      message.success("Scheduled switch cancelled");
      await reload();
    } catch (error) {
      console.error("Error cancelling the switch:", error);
      message.error(error instanceof Error ? error.message : "An error occurred while cancelling the switch.");
    }
  };

  const current = schedule.find((row) => row.status === "current");
  const enabledOptions = strategies
    .filter((strategy) => strategy.enabled)
    .map((strategy) => ({ value: strategy.code, label: STRATEGY_LABELS[strategy.code].title }));

  const columns = [
    {
      title: "From",
      dataIndex: "start_date",
      key: "start_date",
      render: (startDate: string) => (startDate === FIRST_START ? <Text type="secondary">Start</Text> : startDate),
    },
    {
      title: "Strategy",
      dataIndex: "strategy",
      key: "strategy",
      render: (strategy: EnergyPriceType) => <Text strong>{STRATEGY_LABELS[strategy].title}</Text>,
    },
    {
      title: "Status",
      dataIndex: "status",
      key: "status",
      render: (status: SwitchStatus) => <Tag color={STATUS_TAGS[status].color}>{STATUS_TAGS[status].label}</Tag>,
    },
    {
      title: "",
      key: "actions",
      align: "right" as const,
      render: (_: unknown, row: StrategySwitch) =>
        row.status === "scheduled" ? (
          <Popconfirm title="Cancel this switch?" okText="Cancel switch" cancelText="Keep" onConfirm={() => handleCancel(row)}>
            <Button size="small" danger>
              Cancel
            </Button>
          </Popconfirm>
        ) : null,
    },
  ];

  return (
    <Card
      title={
        <span>
          <BranchesOutlined style={{ marginRight: 8 }} />
          Pricing strategies
        </span>
      }
    >
      {loading ? (
        <Flex justify="center" style={{ padding: 32 }}>
          <Spin />
        </Flex>
      ) : (
        <>
          <Text type="secondary">
            Choose which pricing strategies can be used, and from which day a strategy is in use.
          </Text>
          <List
            dataSource={strategies}
            locale={{ emptyText: "No pricing strategies" }}
            renderItem={(strategy) => {
              const { title, description } = STRATEGY_LABELS[strategy.code];
              const locked = strategy.enabled && (strategy.in_use || strategy.scheduled_from !== null);
              return (
                <List.Item
                  key={strategy.code}
                  actions={[
                    <Tooltip
                      key="switch"
                      title={locked ? "In use or scheduled: switch to another strategy first before deactivating it" : undefined}
                    >
                      <Switch
                        aria-label={`${title} active`}
                        checked={strategy.enabled}
                        checkedChildren="Active"
                        unCheckedChildren="Inactive"
                        disabled={locked}
                        loading={saving === strategy.code}
                        onChange={(enabled) => handleToggle(strategy, enabled)}
                      />
                    </Tooltip>,
                  ]}
                >
                  <List.Item.Meta
                    title={
                      <Flex gap={8} align="center" wrap>
                        <Text strong>{title}</Text>
                        {strategy.in_use && <Tag color="success">In use</Tag>}
                        {strategy.scheduled_from && <Tag color="processing">From {strategy.scheduled_from}</Tag>}
                        {!strategy.enabled && <Tag>Inactive</Tag>}
                      </Flex>
                    }
                    description={description}
                  />
                </List.Item>
              );
            }}
          />

          <Divider titlePlacement="start" plain>
            Switch strategy
          </Divider>
          <Form form={form} name="switch_strategy" layout="vertical" style={{ maxWidth: 560 }}>
            <Flex gap={16} wrap>
              <Form.Item
                name="strategy"
                label="Strategy"
                rules={[{ required: true, message: "Please choose a strategy" }]}
                style={{ flex: 1, minWidth: 200 }}
              >
                <Select placeholder="Choose a strategy" options={enabledOptions} />
              </Form.Item>
              <Form.Item
                name="start_date"
                label="In use from"
                rules={[{ required: true, message: "Please choose the first day" }]}
                extra="From 00:00 Dutch time on this day. Tomorrow at the earliest."
                style={{ flex: 1, minWidth: 200 }}
              >
                <DatePicker
                  style={{ width: "100%" }}
                  placeholder="Select first day"
                  disabledDate={(day) => !day.isAfter(dayjs(), "day")}
                />
              </Form.Item>
            </Flex>
            <Button type="primary" loading={scheduling} onClick={handleSchedule}>
              Schedule switch
            </Button>
          </Form>

          <Divider titlePlacement="start" plain>
            Schedule
          </Divider>
          {current && (
            <Text type="secondary">Today {STRATEGY_LABELS[current.strategy].title} is in use.</Text>
          )}
          <Table
            columns={columns}
            dataSource={schedule}
            rowKey="id"
            size="small"
            pagination={false}
            scroll={{ x: "max-content" }}
            style={{ marginTop: 8 }}
          />
        </>
      )}
    </Card>
  );
};

export default PricingStrategiesCard;
