import { useCallback, useEffect, useState } from "react";
import { App, Button, Card, Popconfirm, Table, Tag, Typography } from "antd";
import { LaptopOutlined } from "@ant-design/icons";
import dayjs from "dayjs";
import { useAuth } from "../contexts/AuthContext";
import { getSessions, revokeSession, type AuthSession } from "../services/sessionService";
import { parseUtc } from "../utils/dates";

const when = (value: string) => dayjs(parseUtc(value)).format("YYYY-MM-DD HH:mm");

const DevicesCard: React.FC = () => {
  const { message } = App.useApp();
  const { logout } = useAuth();
  const [sessions, setSessions] = useState<AuthSession[]>([]);
  const [loading, setLoading] = useState(true);
  const [signingOut, setSigningOut] = useState<number | null>(null);

  const load = useCallback(async () => {
    try {
      setSessions(await getSessions());
    } catch (error) {
      console.error("Failed to load devices:", error);
      message.error("Failed to load your devices.");
    } finally {
      setLoading(false);
    }
  }, [message]);

  useEffect(() => {
    load();
  }, [load]);

  const signOut = async (session: AuthSession) => {
    setSigningOut(session.id);
    try {
      if (session.is_current) {
        await logout();
        return;
      }
      await revokeSession(session.id);
      message.success(`${session.device_name} was signed out`);
      await load();
    } catch (error) {
      console.error("Failed to sign out device:", error);
      message.error(error instanceof Error ? error.message : "Failed to sign out that device.");
    } finally {
      setSigningOut(null);
    }
  };

  return (
    <Card
      title={
        <span>
          <LaptopOutlined style={{ marginRight: 8 }} />
          Devices
        </span>
      }
      styles={{ body: { padding: 0 } }}
    >
      <Typography.Paragraph type="secondary" style={{ margin: "16px 16px 0" }}>
        Phones and computers that are signed in to your account.
      </Typography.Paragraph>
      <Table
        columns={[
          {
            title: "Device",
            dataIndex: "device_name",
            key: "device_name",
            render: (name: string, session: AuthSession) => (
              <span>
                {name}
                {session.is_current && (
                  <Tag color="success" style={{ marginLeft: 8 }}>
                    This device
                  </Tag>
                )}
              </span>
            ),
          },
          {
            title: "Signed in",
            dataIndex: "created",
            key: "created",
            render: (created: string) => when(created),
          },
          {
            title: "Last used",
            dataIndex: "last_used_at",
            key: "last_used_at",
            render: (lastUsed: string) => when(lastUsed),
          },
          {
            key: "action",
            align: "right" as const,
            render: (_: unknown, session: AuthSession) => (
              <Popconfirm
                title={`Sign out ${session.device_name}?`}
                description="It will need a new login link to sign in again."
                okText="Sign out"
                okButtonProps={{ danger: true }}
                onConfirm={() => signOut(session)}
              >
                <Button
                  type="text"
                  danger
                  aria-label={`Sign out ${session.device_name}`}
                  loading={signingOut === session.id}
                >
                  Sign out
                </Button>
              </Popconfirm>
            ),
          },
        ]}
        dataSource={sessions}
        loading={loading}
        rowKey="id"
        pagination={false}
        locale={{ emptyText: "No devices are signed in" }}
        scroll={{ x: "max-content" }}
      />
    </Card>
  );
};

export default DevicesCard;
