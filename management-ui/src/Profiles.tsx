import React, { useEffect, useState } from 'react';
import { App, Card, Table, Tag, Typography } from 'antd';
import { chargingProfileService, ChargingProfile } from './services/chargingProfileService';

/** The charging profiles come with the system. This page only shows what each of them does. */
const Profiles: React.FC = () => {
  const { message } = App.useApp();
  const [profiles, setProfiles] = useState<ChargingProfile[]>([]);
  const [loading, setLoading] = useState(false);

  const fetchProfiles = async () => {
    setLoading(true);
    try {
      setProfiles(await chargingProfileService.getProfiles());
    } catch (error) {
      message.error('Failed to load profiles');
      console.error('Error fetching profiles:', error);
    }
    setLoading(false);
  };

  useEffect(() => {
    fetchProfiles();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const columns = [
    {
      title: 'Name',
      dataIndex: 'name',
      key: 'name',
      render: (name: string, profile: ChargingProfile) => (
        <>
          {name} {profile.is_default && <Tag color="blue">Default</Tag>}
        </>
      ),
    },
    {
      title: 'What it does',
      dataIndex: 'summary',
      key: 'summary',
    },
    {
      title: 'Residents can choose it',
      dataIndex: 'unavailable_reason',
      key: 'available',
      render: (reason: string | null) =>
        reason === null ? <Tag color="green">Yes</Tag> : <Tag color="orange">{reason}</Tag>,
    },
  ];

  return (
    <Card title="Profiles" styles={{ body: { padding: 0 } }}>
      <Typography.Paragraph type="secondary" style={{ padding: '16px 16px 0' }}>
        These charging profiles come with the system. A resident picks one in the resident portal. The default profile
        applies until they do.
      </Typography.Paragraph>
      <Table
        columns={columns}
        dataSource={profiles}
        loading={loading}
        rowKey="id"
        scroll={{ x: 'max-content' }}
        pagination={false}
      />
    </Card>
  );
};

export default Profiles;
