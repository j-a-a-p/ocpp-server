import { useEffect, useState } from "react";
import { Alert } from "antd";
import { FieldTimeOutlined } from "@ant-design/icons";
import type { Card } from "../services/cardService";
import { parseUtc } from "../utils/dates";

interface CardTrialAlertProps {
  cards: Card[];
  /** Called when the time of a card is up, so the cards are loaded again: the card is offboarded or has been used. */
  onExpired: () => void;
}

const formatCountdown = (milliseconds: number): string => {
  const seconds = Math.max(0, Math.ceil(milliseconds / 1000));
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
};

/** After a card is added: tells the resident to start charging with it, and counts down the 10 minutes it has. */
const CardTrialAlert: React.FC<CardTrialAlertProps> = ({ cards, onExpired }) => {
  const [now, setNow] = useState(() => Date.now());

  const trials = cards
    .filter((card) => card.onboarding_expires_at)
    .map((card) => ({ card, remaining: parseUtc(card.onboarding_expires_at as string).getTime() - now }));
  const running = trials.filter((trial) => trial.remaining > 0);
  const timeIsUp = trials.some((trial) => trial.remaining <= 0);
  const counting = trials.length > 0;

  useEffect(() => {
    if (!counting) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [counting]);

  useEffect(() => {
    if (timeIsUp) onExpired();
  }, [timeIsUp, onExpired]);

  return (
    <>
      {running.map(({ card, remaining }) => (
        <Alert
          key={card.rfid}
          type="info"
          showIcon
          icon={<FieldTimeOutlined />}
          message={
            <span>
              Start charging with your new card within <strong style={{ fontVariantNumeric: "tabular-nums" }}>{formatCountdown(remaining)}</strong>
            </span>
          }
          description={`${card.name || card.rfid} is added to your account. Hold it against a charger and start a charge. If you do not start charging within 10 minutes, the card is offboarded: it is removed from your account and you have to add it again.`}
        />
      ))}
    </>
  );
};

export default CardTrialAlert;
