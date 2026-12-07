import { Button, Flex, Grid, Typography } from "antd";
import { LineChartOutlined, SettingOutlined } from "@ant-design/icons";
import { useNavigate } from "react-router-dom";
import { useAuth } from "../contexts/AuthContext";
import BrandMark from "./BrandMark";
import ChargingProfileSwitcher from "./ChargingProfileSwitcher";
import ThemeToggle from "./ThemeToggle";
import LogoutButton from "./LogoutButton";

const { Text } = Typography;

const AppHeader: React.FC = () => {
  const navigate = useNavigate();
  const { user } = useAuth();
  // Next to the icon the menu items have a name, when there is room for it.
  const screens = Grid.useBreakpoint();
  const isResident = user?.roles.includes("resident") ?? false;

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
        {isResident && <ChargingProfileSwitcher />}
        <Button type="text" icon={<LineChartOutlined />} aria-label="Analysis" onClick={() => navigate("/analysis")}>
          {screens.sm ? "Analysis" : null}
        </Button>
        <Button type="text" icon={<SettingOutlined />} aria-label="Settings" onClick={() => navigate("/settings")} />
        <ThemeToggle />
        <LogoutButton />
      </div>
    </header>
  );
};

export default AppHeader;
