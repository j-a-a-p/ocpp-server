import { Button, Flex, Typography } from "antd";
import { SettingOutlined } from "@ant-design/icons";
import { useNavigate } from "react-router-dom";
import BrandMark from "./BrandMark";
import ThemeToggle from "./ThemeToggle";
import LogoutButton from "./LogoutButton";

const { Text } = Typography;

const AppHeader: React.FC = () => {
  const navigate = useNavigate();

  return (
    <header className="app-header">
      <div className="app-header-inner">
        <BrandMark />
        <Flex vertical style={{ flex: 1, lineHeight: 1.25 }}>
          <Text strong style={{ fontSize: 16 }}>
            Charger
          </Text>
          <Text type="secondary" style={{ fontSize: 12 }}>
            Resident portal
          </Text>
        </Flex>
        <Button type="text" icon={<SettingOutlined />} aria-label="Settings" onClick={() => navigate("/settings")} />
        <ThemeToggle />
        <LogoutButton />
      </div>
    </header>
  );
};

export default AppHeader;
