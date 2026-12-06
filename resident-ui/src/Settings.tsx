import { Link } from "react-router-dom";
import { ArrowLeftOutlined } from "@ant-design/icons";
import AppHeader from "./components/AppHeader";
import DevicesCard from "./components/DevicesCard";

const Settings: React.FC = () => (
  <>
    <AppHeader />
    <main className="page-container">
      <Link to="/" aria-label="Home" style={{ display: "inline-flex", alignItems: "center", gap: 8, marginBottom: 16 }}>
        <ArrowLeftOutlined />
        Home
      </Link>
      <DevicesCard />
    </main>
  </>
);

export default Settings;
