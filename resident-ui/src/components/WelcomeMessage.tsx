import { Card, Typography } from "antd";
import type { ChargeTransaction } from "../services/chargeTransactionService";
import type { ChargingNow } from "../services/chargingNowService";
import { formatEuro, transactionCost } from "../utils/format";
import { calculateGreenImpact } from "../utils/impact";

const { Paragraph, Title } = Typography;

interface WelcomeMessageProps {
  fullName: string;
  /** Null while the status has not been loaded. */
  chargingNow: ChargingNow | null;
  transactions: ChargeTransaction[];
  /** What a liter of petrol costs. Null while it is not known. */
  petrolPriceEurLiter: number | null;
}

const rateText = (status: ChargingNow): string => {
  if (status.rate_eur_kwh === null) return "The charge rate now is not known yet.";
  const which = status.tariff ?? "day ahead";
  return `The charge rate now is ${formatEuro(status.rate_eur_kwh, 4)} per kWh (${which}).`;
};

/** The first thing on the page: who is signed in, whether they are charging, the rate, and what petrol would have cost. */
const WelcomeMessage: React.FC<WelcomeMessageProps> = ({ fullName, chargingNow, transactions, petrolPriceEurLiter }) => {
  const energy = transactions.reduce((sum, transaction) => sum + (transaction.final_energy_kwh || 0), 0);
  const evCost = transactions.reduce((sum, transaction) => sum + transactionCost(transaction), 0);
  const impact = calculateGreenImpact(energy, petrolPriceEurLiter ?? 0);
  const saved = impact.petrolCostEur - evCost;

  const charging = chargingNow === null ? null : chargingNow.charging ? "charging" : "not charging";

  return (
    <Card>
      <Title level={4} style={{ marginTop: 0 }}>
        Welcome {fullName}
      </Title>
      <Paragraph style={{ marginBottom: petrolPriceEurLiter === null ? 0 : undefined }}>
        {charging === null ? "Checking whether you are charging…" : `You are currently ${charging}.`}
        {chargingNow && ` ${rateText(chargingNow)}`}
      </Paragraph>
      {petrolPriceEurLiter !== null && (
        <Paragraph style={{ marginBottom: 0 }}>
          You paid {formatEuro(evCost)} for charging. The same energy in a petrol car would have cost {formatEuro(impact.petrolCostEur)}
          {saved > 0 ? `, so you saved ${formatEuro(saved)}.` : "."}
        </Paragraph>
      )}
    </Card>
  );
};

export default WelcomeMessage;
