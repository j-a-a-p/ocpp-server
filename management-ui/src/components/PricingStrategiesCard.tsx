import { useEffect, useRef, useState } from "react";
import { App, Card, Flex, List, Spin, Switch, Tag, Tooltip, Typography } from "antd";
import { BranchesOutlined } from "@ant-design/icons";
import type { EnergyPriceType } from "../services/energyPriceService";
import { getPricingStrategies, setPricingStrategyEnabled, type PricingStrategy } from "../services/pricingStrategyService";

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

interface Props {
  /** Changes when the strategy in use may have changed elsewhere (the energy price was saved): the list is read again. */
  refreshKey?: number;
  /** Called with the strategies that are shown, after they were loaded and after every change. */
  onChange?: (strategies: PricingStrategy[]) => void;
}

const PricingStrategiesCard: React.FC<Props> = ({ refreshKey = 0, onChange }) => {
  const { message } = App.useApp();
  const [strategies, setStrategies] = useState<PricingStrategy[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState<EnergyPriceType | null>(null);
  const onChangeRef = useRef(onChange);

  useEffect(() => {
    onChangeRef.current = onChange;
  }, [onChange]);

  const show = (next: PricingStrategy[]) => {
    setStrategies(next);
    onChangeRef.current?.(next);
  };

  useEffect(() => {
    let cancelled = false;
    getPricingStrategies()
      .then((loaded) => {
        if (cancelled) return;
        setStrategies(loaded);
        onChangeRef.current?.(loaded);
      })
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
  }, [refreshKey, message]);

  const handleToggle = async (strategy: PricingStrategy, enabled: boolean) => {
    setSaving(strategy.code);
    try {
      const saved = await setPricingStrategyEnabled(strategy.code, enabled);
      show(strategies.map((current) => (current.code === saved.code ? saved : current)));
      message.success(`${STRATEGY_LABELS[strategy.code].title} ${enabled ? "activated" : "deactivated"}`);
    } catch (error) {
      console.error("Error saving the pricing strategy:", error);
      message.error(error instanceof Error ? error.message : "An error occurred while saving the pricing strategy.");
    } finally {
      setSaving(null);
    }
  };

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
            Choose which pricing strategies can be used. Only an active strategy can be chosen as the price type below.
          </Text>
          <List
            dataSource={strategies}
            locale={{ emptyText: "No pricing strategies" }}
            renderItem={(strategy) => {
              const { title, description } = STRATEGY_LABELS[strategy.code];
              return (
                <List.Item
                  key={strategy.code}
                  actions={[
                    <Tooltip
                      key="switch"
                      title={strategy.in_use ? "In use: choose another price type below before deactivating it" : undefined}
                    >
                      <Switch
                        aria-label={`${title} active`}
                        checked={strategy.enabled}
                        checkedChildren="Active"
                        unCheckedChildren="Inactive"
                        disabled={strategy.in_use && strategy.enabled}
                        loading={saving === strategy.code}
                        onChange={(enabled) => handleToggle(strategy, enabled)}
                      />
                    </Tooltip>,
                  ]}
                >
                  <List.Item.Meta
                    title={
                      <Flex gap={8} align="center">
                        <Text strong>{title}</Text>
                        {strategy.in_use && <Tag color="success">In use</Tag>}
                        {!strategy.enabled && <Tag>Inactive</Tag>}
                      </Flex>
                    }
                    description={description}
                  />
                </List.Item>
              );
            }}
          />
        </>
      )}
    </Card>
  );
};

export default PricingStrategiesCard;
