import { useMemo } from "react";
import { Col, Row, theme } from "antd";
import { CarOutlined, HistoryOutlined, SunOutlined } from "@ant-design/icons";
import type { ChargeTransaction } from "../services/chargeTransactionService";
import { calculateGreenImpact } from "../utils/impact";
import StatTile from "./StatTile";
import TreeIcon from "./TreeIcon";

interface GreenImpactCardsProps {
  transactions: ChargeTransaction[];
  loading: boolean;
}

/** The feel good numbers: what charging with green electricity saved. */
const GreenImpactCards: React.FC<GreenImpactCardsProps> = ({ transactions, loading }) => {
  const { token } = theme.useToken();

  const impact = useMemo(() => {
    const energy = transactions.reduce((sum, transaction) => sum + (transaction.final_energy_kwh || 0), 0);
    return calculateGreenImpact(energy);
  }, [transactions]);

  return (
    <Row gutter={[16, 16]}>
      <Col xs={24} sm={12} lg={6}>
        <StatTile
          title="CO₂ saved"
          value={impact.co2SavedKg}
          precision={1}
          suffix="kg"
          icon={<SunOutlined />}
          color={token.colorSuccess}
          background={token.colorSuccessBg}
          loading={loading}
        />
      </Col>
      <Col xs={24} sm={12} lg={6}>
        <StatTile
          title="Tree-years of CO₂ absorbed"
          value={impact.treeYears}
          precision={1}
          icon={<TreeIcon />}
          color={token.colorSuccess}
          background={token.colorSuccessBg}
          loading={loading}
        />
      </Col>
      <Col xs={24} sm={12} lg={6}>
        <StatTile
          title="Petrol not burned"
          value={impact.petrolLiters}
          precision={1}
          suffix="L"
          icon={<CarOutlined />}
          color={token.colorSuccess}
          background={token.colorSuccessBg}
          loading={loading}
        />
      </Col>
      <Col xs={24} sm={12} lg={6}>
        <StatTile title="Charging sessions" value={transactions.length} icon={<HistoryOutlined />} loading={loading} />
      </Col>
    </Row>
  );
};

export default GreenImpactCards;
