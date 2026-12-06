import { useCallback, useEffect, useMemo, useState } from "react";
import { Alert, App, Col, Flex, Row } from "antd";
import dayjs from "dayjs";
import { useAuth } from "./contexts/AuthContext";
import { getHouseholdMembers, inviteHouseholdMember, type HouseholdMember } from "./services/householdService";
import HouseholdMembersCard from "./components/HouseholdMembersCard";
import UpcomingResidencyLanding from "./components/UpcomingResidencyLanding";
import { calculateMonthlyEnergyStats, getAllCurrentResidentTransactions, type ChargeTransaction } from "./services/chargeTransactionService";
import { addCard, getMyCards, getRefusedCards, updateCardName, type Card as CardType, type RefusedCard } from "./services/cardService";
import AppHeader from "./components/AppHeader";
import { getSettings } from "./services/settingsService";
import { getChargingNow, type ChargingNow } from "./services/chargingNowService";
import WelcomeMessage from "./components/WelcomeMessage";
import GreenImpactCards from "./components/GreenImpactCards";
import YearlyEnergyCard from "./components/YearlyEnergyCard";
import MonthlyUsageCard from "./components/MonthlyUsageCard";
import ChargesCard from "./components/ChargesCard";
import MyCardsCard from "./components/MyCardsCard";
import NewCardAlert from "./components/NewCardAlert";
import CardTrialAlert from "./components/CardTrialAlert";

const REFRESH_MS = 5000;

const Home: React.FC = () => {
  const { message } = App.useApp();
  const { user } = useAuth();
  // Only a resident can charge. A manager who is not a resident only has the management portal.
  // (The API enforces this too, this only decides what is shown.)
  const isResident = user ? user.roles.includes("resident") : true;
  const residencyState = user?.residency_state ?? null;
  const isUpcoming = isResident && residencyState === "upcoming" && Boolean(user?.residency_start_date);
  const isEnded = isResident && residencyState === "ended";
  const isMainMember = user ? (user.is_main_member ?? user.household_head_id === null) : false;
  // Only the main member of an active or upcoming household can invite household members.
  const canInviteHousehold = isResident && user !== null && isMainMember && !isEnded;
  const location = user?.location?.label ?? null;
  const [householdMembers, setHouseholdMembers] = useState<HouseholdMember[]>([]);
  const [householdLoading, setHouseholdLoading] = useState(true);
  const [transactions, setTransactions] = useState<ChargeTransaction[]>([]);
  const [transactionsLoading, setTransactionsLoading] = useState(true);
  const [cards, setCards] = useState<CardType[]>([]);
  const [cardsLoading, setCardsLoading] = useState(true);
  const [refusedCards, setRefusedCards] = useState<RefusedCard[]>([]);
  const [petrolPrice, setPetrolPrice] = useState<number | null>(null);
  const [chargingNow, setChargingNow] = useState<ChargingNow | null>(null);

  const monthlyStats = useMemo(() => calculateMonthlyEnergyStats(transactions), [transactions]);

  const loadTransactions = useCallback(async () => {
    try {
      setTransactions(await getAllCurrentResidentTransactions());
    } catch (error) {
      console.error("Error fetching charge transactions:", error);
      message.error("Failed to load your charging sessions");
    } finally {
      setTransactionsLoading(false);
    }
  }, [message]);

  const loadCards = useCallback(async () => {
    try {
      setCards(await getMyCards());
    } catch (error) {
      console.error("Error fetching my cards:", error);
    } finally {
      setCardsLoading(false);
    }
  }, []);

  const loadRefusedCards = useCallback(async () => {
    try {
      setRefusedCards(await getRefusedCards());
    } catch (error) {
      console.error("Error fetching refused cards:", error);
    }
  }, []);

  const loadChargingNow = useCallback(async () => {
    try {
      setChargingNow(await getChargingNow());
    } catch (error) {
      console.error("Error fetching the charging status:", error);
    }
  }, []);

  const loadPetrolPrice = useCallback(async () => {
    try {
      setPetrolPrice((await getSettings()).petrol_price_eur_liter);
    } catch (error) {
      // Without the petrol price the comparison with petrol is left out.
      console.error("Error fetching the settings:", error);
    }
  }, []);

  const loadHouseholdMembers = useCallback(async () => {
    try {
      setHouseholdMembers(await getHouseholdMembers());
    } catch (error) {
      console.error("Error fetching household members:", error);
      message.error("Failed to load your household members");
    } finally {
      setHouseholdLoading(false);
    }
  }, [message]);

  useEffect(() => {
    if (!isResident || isUpcoming) return;
    loadTransactions();
    loadCards();
    loadPetrolPrice();
    loadChargingNow();
    if (!isEnded) {
      loadRefusedCards();
    }
  }, [isResident, isUpcoming, isEnded, loadTransactions, loadCards, loadPetrolPrice, loadChargingNow, loadRefusedCards]);

  // The rate and whether a session is going on change while the page is open.
  useEffect(() => {
    if (!isResident || isUpcoming) return;
    const timer = setInterval(loadChargingNow, REFRESH_MS);
    return () => clearInterval(timer);
  }, [isResident, isUpcoming, loadChargingNow]);

  // A card that a charger refuses shows up as a question on top of the page, so look for new ones while the page is open.
  useEffect(() => {
    if (!isResident || isUpcoming || isEnded) return;
    const timer = setInterval(loadRefusedCards, REFRESH_MS);
    return () => clearInterval(timer);
  }, [isResident, isUpcoming, isEnded, loadRefusedCards]);

  // A card on trial stops being on trial when it is used for a charge, so keep looking until then.
  const hasCardOnTrial = cards.some((card) => card.onboarding_expires_at);
  useEffect(() => {
    if (!hasCardOnTrial) return;
    const timer = setInterval(loadCards, REFRESH_MS);
    return () => clearInterval(timer);
  }, [hasCardOnTrial, loadCards]);

  useEffect(() => {
    if (canInviteHousehold) loadHouseholdMembers();
  }, [canInviteHousehold, loadHouseholdMembers]);

  const handleInviteHouseholdMember = async (member: { full_name: string; email: string }) => {
    try {
      await inviteHouseholdMember(member);
      message.success("Invitation sent");
      loadHouseholdMembers();
      return true;
    } catch (error) {
      message.error(error instanceof Error ? error.message : "Failed to invite household member");
      return false;
    }
  };

  const handleAddCard = async (stationId: string) => {
    try {
      await addCard(stationId);
      message.success("Card added: start charging with it within 10 minutes");
      loadCards();
      loadRefusedCards();
    } catch (error) {
      console.error("Error adding card:", error);
      message.error("Failed to add card");
    }
  };

  const handleRenameCard = async (rfid: string, name: string) => {
    try {
      await updateCardName(rfid, name);
      message.success("Card renamed");
      loadCards();
    } catch (error) {
      console.error("Error updating card name:", error);
      message.error("Failed to rename card");
    }
  };

  if (!isResident) {
    return (
      <>
        <AppHeader />
        <main className="page-container">
          <Alert
            type="info"
            showIcon
            message="Your account cannot charge"
            description={
              <>
                Your account is a manager account without charging. You can manage the chargers in the{" "}
                <a href="/management-ui/">management portal</a>.
              </>
            }
          />
        </main>
      </>
    );
  }

  if (isUpcoming && user?.residency_start_date) {
    return (
      <>
        <AppHeader />
        <main className="page-container">
          <Row gutter={[16, 16]}>
            <Col span={24}>
              <UpcomingResidencyLanding
                fullName={user.full_name}
                location={location}
                startDate={user.residency_start_date}
                isMainMember={isMainMember}
              />
            </Col>
            {canInviteHousehold && (
              <Col span={24}>
                <HouseholdMembersCard
                  members={householdMembers}
                  loading={householdLoading}
                  location={location}
                  onInvite={handleInviteHouseholdMember}
                />
              </Col>
            )}
          </Row>
        </main>
      </>
    );
  }

  const formattedEndDate = user?.residency_end_date ? dayjs(user.residency_end_date).format("D MMMM YYYY") : null;

  return (
    <>
      <AppHeader />
      <main className="page-container">
        <Row gutter={[16, 16]}>
          <Col span={24}>
            <WelcomeMessage fullName={user?.full_name ?? ""} chargingNow={chargingNow} transactions={transactions} petrolPriceEurLiter={petrolPrice} />
          </Col>
          {!isEnded && (refusedCards.length > 0 || hasCardOnTrial) && (
            <Col span={24}>
              <Flex vertical gap={16}>
                <NewCardAlert refusedCards={refusedCards} onAdd={handleAddCard} />
                <CardTrialAlert cards={cards} onExpired={loadCards} />
              </Flex>
            </Col>
          )}
          {isEnded && formattedEndDate && (
            <Col span={24}>
              <Alert
                type="warning"
                showIcon
                message={`Your residency ended on ${formattedEndDate}`}
                description="Charging is disabled and your account is read-only. You can still view your past charging sessions and cards."
              />
            </Col>
          )}
          {!isEnded && formattedEndDate && (
            <Col span={24}>
              <Alert
                type="info"
                showIcon
                message={`Your residency ends on ${formattedEndDate}`}
                description="Charging stops automatically after this date. You will still be able to sign in read-only to view your past charging sessions."
              />
            </Col>
          )}
          <Col span={24}>
            <GreenImpactCards transactions={transactions} loading={transactionsLoading} />
          </Col>
          <Col span={24}>
            <YearlyEnergyCard transactions={transactions} loading={transactionsLoading} />
          </Col>
          <Col span={24}>
            <MonthlyUsageCard stats={monthlyStats} loading={transactionsLoading} />
          </Col>
          <Col span={24}>
            <ChargesCard transactions={transactions} loading={transactionsLoading} />
          </Col>
          <Col span={24}>
            <MyCardsCard cards={cards} loading={cardsLoading} onRename={handleRenameCard} readOnly={isEnded} />
          </Col>
          {canInviteHousehold && (
            <Col span={24}>
              <HouseholdMembersCard
                members={householdMembers}
                loading={householdLoading}
                location={location}
                onInvite={handleInviteHouseholdMember}
              />
            </Col>
          )}
        </Row>
      </main>
    </>
  );
};

export default Home;
