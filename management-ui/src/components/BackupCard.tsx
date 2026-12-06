import { useState } from "react";
import { App, Button, Card, Typography } from "antd";
import { DatabaseOutlined, DownloadOutlined } from "@ant-design/icons";
import { createBackup, saveFile } from "../services/backupService";

const BackupCard: React.FC = () => {
  const { message } = App.useApp();
  const [creating, setCreating] = useState(false);

  const handleBackup = async () => {
    setCreating(true);
    try {
      const backup = await createBackup();
      saveFile(backup);
      message.success(`Backup downloaded: ${backup.filename}`);
    } catch (error) {
      console.error("Error creating the backup:", error);
      message.error(error instanceof Error ? error.message : "An error occurred while creating the backup.");
    } finally {
      setCreating(false);
    }
  };

  return (
    <Card
      title={
        <span>
          <DatabaseOutlined style={{ marginRight: 8 }} />
          Database backup
        </span>
      }
    >
      <Typography.Paragraph type="secondary" style={{ maxWidth: 560 }}>
        Generates a snapshot of the database on the server and downloads it. The snapshot is consistent, also while chargers are charging.
      </Typography.Paragraph>
      <Button type="primary" icon={<DownloadOutlined />} loading={creating} onClick={handleBackup}>
        {creating ? "Creating backup..." : "Create and download backup"}
      </Button>
    </Card>
  );
};

export default BackupCard;
