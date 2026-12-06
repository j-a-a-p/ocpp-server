import { useState } from "react";
import { Alert, Button, Flex, Typography } from "antd";
import { CreditCardOutlined } from "@ant-design/icons";
import type { RefusedCard } from "../services/cardService";
import { parseUtc } from "../utils/dates";

const { Text } = Typography;

interface NewCardAlertProps {
  /** The cards that a charger refused in the last minutes, newest first. */
  refusedCards: RefusedCard[];
  /** Adds the card that was last refused at the station. */
  onAdd: (stationId: string) => Promise<void> | void;
}

/** A warning on top of the page when a charger refused a card: asks if it is a new card of the resident, and adds it on yes. */
const NewCardAlert: React.FC<NewCardAlertProps> = ({ refusedCards, onAdd }) => {
  const [dismissed, setDismissed] = useState<number[]>([]);
  const [adding, setAdding] = useState(false);

  // The newest refused card: the API adds the last card that was refused at a station.
  const refused = refusedCards.find((card) => !dismissed.includes(card.id));
  if (!refused) return null;

  const handleAdd = async () => {
    setAdding(true);
    try {
      await onAdd(refused.station_id);
    } finally {
      setAdding(false);
    }
  };

  return (
    <Alert
      type="warning"
      showIcon
      icon={<CreditCardOutlined />}
      closable={{ closeIcon: true, "aria-label": "Not now" }}
      onClose={() => setDismissed((ids) => [...ids, refused.id])}
      message="Do you want to add a new card?"
      description={
        <Flex vertical gap={8}>
          <Text>
            A card was refused at {refused.station_id} at {parseUtc(refused.created).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}.
            If it is yours, add it to your account.
          </Text>
          <Flex align="center" gap={12} wrap>
            <Button type="primary" loading={adding} onClick={handleAdd}>
              Yes, add this card
            </Button>
            <Text type="secondary" style={{ fontSize: 12 }}>
              Card number {refused.rfid}
            </Text>
          </Flex>
        </Flex>
      }
    />
  );
};

export default NewCardAlert;
