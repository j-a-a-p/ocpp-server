import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { App, Card, Col, Empty, Flex, Row, Skeleton, Tag, theme, Tooltip, Typography } from "antd";
import { HomeOutlined, ThunderboltOutlined } from "@ant-design/icons";
import dayjs from "dayjs";
import { getHouseholdSummary, type HouseholdChange, type HouseholdSummary } from "../services/householdService";
import { formatInteger } from "../utils/format";
import StatTile from "./StatTile";

const { Text } = Typography;

/** "today", "tomorrow", "in 3 days", "yesterday", "12 days ago" */
const relativeDay = (date: string): string => {
  const days = dayjs(date).startOf("day").diff(dayjs().startOf("day"), "day");
  if (days === 0) return "today";
  if (days === 1) return "tomorrow";
  if (days === -1) return "yesterday";
  return days > 0 ? `in ${days} days` : `${-days} days ago`;
};

const peopleLabel = (count: number) => (count === 1 ? "1 person" : `${formatInteger(count)} people`);

const ChangeRow: React.FC<{ change: HouseholdChange }> = ({ change }) => {
  const { token } = theme.useToken();
  const past = dayjs(change.date).startOf("day").isBefore(dayjs().startOf("day"));
  const starts = change.change === "starts";

  return (
    <Flex align="center" gap={12} wrap style={past ? { opacity: 0.65 } : undefined}>
      <Flex vertical style={{ width: 84, flex: "none" }}>
        <Text strong>{dayjs(change.date).format("D MMM")}</Text>
        <Text type="secondary" style={{ fontSize: 12 }}>
          {relativeDay(change.date)}
        </Text>
      </Flex>
      <Tag color={starts ? "success" : "warning"} style={{ margin: 0, width: 64, textAlign: "center" }}>
        {starts ? "Starts" : "Ends"}
      </Tag>
      <Flex vertical style={{ minWidth: 0, flex: 1 }}>
        <Link to="/households" style={{ color: token.colorText, fontWeight: 600 }}>
          {change.location}
        </Link>
        <Text type="secondary" style={{ fontSize: 12 }}>
          {[change.main_member_name, peopleLabel(change.member_count)].filter(Boolean).join(" · ")}
        </Text>
      </Flex>
    </Flex>
  );
};

/** The households on the dashboard: how many there are, how many are charging, and the residencies that start or end around today. */
const HouseholdOverview: React.FC = () => {
  const { message } = App.useApp();
  const { token } = theme.useToken();
  const [loading, setLoading] = useState(true);
  const [summary, setSummary] = useState<HouseholdSummary | null>(null);

  useEffect(() => {
    let cancelled = false;
    getHouseholdSummary()
      .then((data) => {
        if (!cancelled) setSummary(data);
      })
      .catch((error) => {
        console.error("Failed to load the household summary:", error);
        if (!cancelled) message.error("Failed to load the households.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [message]);

  const activityDays = summary?.activity_days ?? 30;
  const windowDays = summary?.change_window_days ?? 30;
  const notCounted = [
    summary && summary.upcoming_households > 0 ? `${formatInteger(summary.upcoming_households)} upcoming` : null,
    summary && summary.ended_households > 0 ? `${formatInteger(summary.ended_households)} ended` : null,
  ].filter(Boolean);

  return (
    <Row gutter={[16, 16]}>
      <Col xs={24} xl={10}>
        <Row gutter={[16, 16]}>
          <Col xs={24} sm={12} xl={24}>
            <Tooltip title={`Households that live there now${notCounted.length ? ` (not counted: ${notCounted.join(", ")})` : ""}`}>
              <div style={{ height: "100%" }}>
                <StatTile title="Households" value={summary?.active_households ?? 0} icon={<HomeOutlined />} loading={loading} />
              </div>
            </Tooltip>
          </Col>
          <Col xs={24} sm={12} xl={24}>
            <Tooltip title={`Households with a charge in the last ${activityDays} days`}>
              <div style={{ height: "100%" }}>
                <StatTile
                  title={`Charging, last ${activityDays} days`}
                  value={summary?.charging_households ?? 0}
                  icon={<ThunderboltOutlined />}
                  color={token.colorSuccess}
                  background={token.colorSuccessBg}
                  loading={loading}
                />
              </div>
            </Tooltip>
          </Col>
        </Row>
      </Col>
      <Col xs={24} xl={14}>
        <Card
          title="Household changes"
          extra={<Text type="secondary">{`${windowDays} days back and ahead`}</Text>}
          style={{ height: "100%" }}
        >
          {loading ? (
            <Skeleton active paragraph={{ rows: 3 }} title={false} />
          ) : summary && summary.changes.length > 0 ? (
            <Flex vertical gap={16}>
              {summary.changes.map((change) => (
                <ChangeRow key={`${change.household_id}-${change.change}`} change={change} />
              ))}
            </Flex>
          ) : (
            <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={`No residency starts or ends within ${windowDays} days of today`} />
          )}
        </Card>
      </Col>
    </Row>
  );
};

export default HouseholdOverview;
