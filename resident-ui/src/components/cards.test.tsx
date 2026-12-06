import { fireEvent, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { renderWithProviders } from "../test/render";
import MyCardsCard from "./MyCardsCard";
import NewCardAlert from "./NewCardAlert";
import CardTrialAlert from "./CardTrialAlert";

// Ant Design confirms an edit on the keyCode of Enter, which userEvent.type("{Enter}") does not set.
const pressEnter = (element: HTMLElement) => {
  fireEvent.keyDown(element, { key: "Enter", keyCode: 13 });
  fireEvent.keyUp(element, { key: "Enter", keyCode: 13 });
};

describe("MyCardsCard", () => {
  const cards = [
    { rfid: "04AABBCC", name: "Tesla", resident_id: 1 },
    { rfid: "04DDEEFF", name: "", resident_id: 1 },
  ];

  it("lists the cards with their number and the count", () => {
    renderWithProviders(<MyCardsCard cards={cards} loading={false} onRename={vi.fn()} />);

    expect(screen.getByText("Tesla")).toBeInTheDocument();
    expect(screen.getByText("04AABBCC")).toBeInTheDocument();
    expect(screen.getByText("Unnamed card")).toBeInTheDocument();
    expect(screen.getByText("2")).toBeInTheDocument();
  });

  it("says which card a manager switched off", () => {
    renderWithProviders(
      <MyCardsCard cards={[{ ...cards[0], enabled: true }, { ...cards[1], name: "Lost fob", enabled: false }]} loading={false} onRename={vi.fn()} />
    );

    expect(screen.getAllByText("Disabled by a manager")).toHaveLength(1);
  });

  it("explains when there are no cards", () => {
    renderWithProviders(<MyCardsCard cards={[]} loading={false} onRename={vi.fn()} />);

    expect(screen.getByText("No cards linked to your account yet")).toBeInTheDocument();
  });

  it("renames a card with the trimmed new name", async () => {
    const onRename = vi.fn();
    renderWithProviders(<MyCardsCard cards={[cards[0]]} loading={false} onRename={onRename} />);

    await userEvent.click(screen.getByRole("button", { name: /rename card/i }));
    const input = screen.getByRole("textbox");
    await userEvent.clear(input);
    await userEvent.type(input, "  Nissan Leaf  ");
    pressEnter(input);

    expect(onRename).toHaveBeenCalledExactlyOnceWith("04AABBCC", "Nissan Leaf");
  });

  it("does not rename when the name stays the same", async () => {
    const onRename = vi.fn();
    renderWithProviders(<MyCardsCard cards={[cards[0]]} loading={false} onRename={onRename} />);

    await userEvent.click(screen.getByRole("button", { name: /rename card/i }));
    pressEnter(screen.getByRole("textbox"));

    expect(onRename).not.toHaveBeenCalled();
  });
});

describe("NewCardAlert", () => {
  const refused = [
    { id: 6, rfid: "CAFEBABE", station_id: "CP2", created: "2026-11-22T08:05:00" },
    { id: 5, rfid: "DEADBEEF", station_id: "CP1", created: "2026-11-22T08:00:00" },
  ];

  it("shows nothing when no card was refused", () => {
    const { container } = renderWithProviders(<NewCardAlert refusedCards={[]} onAdd={vi.fn()} />);

    expect(container.querySelector(".ant-alert")).toBeNull();
  });

  it("asks as a warning if the newest refused card is a new card", () => {
    renderWithProviders(<NewCardAlert refusedCards={refused} onAdd={vi.fn()} />);

    expect(screen.getByText("Do you want to add a new card?")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveClass("ant-alert-warning");
    expect(screen.getByText(/refused at CP2/)).toBeInTheDocument();
    expect(screen.getByText("Card number CAFEBABE")).toBeInTheDocument();
  });

  it("adds the card at once on yes, without another question", async () => {
    const onAdd = vi.fn();
    renderWithProviders(<NewCardAlert refusedCards={refused} onAdd={onAdd} />);

    await userEvent.click(screen.getByRole("button", { name: /yes, add this card/i }));

    expect(onAdd).toHaveBeenCalledExactlyOnceWith("CP2");
  });

  it("goes away on not now and shows the next refused card", async () => {
    renderWithProviders(<NewCardAlert refusedCards={refused} onAdd={vi.fn()} />);

    await userEvent.click(screen.getByRole("button", { name: /not now/i }));

    expect(await screen.findByText("Card number DEADBEEF")).toBeInTheDocument();
    expect(screen.queryByText("Card number CAFEBABE")).not.toBeInTheDocument();
  });
});

describe("CardTrialAlert", () => {
  const inMinutes = (minutes: number) => new Date(Date.now() + minutes * 60_000).toISOString();

  it("tells the resident to start charging within the time that is left", () => {
    renderWithProviders(
      <CardTrialAlert cards={[{ rfid: "04AABBCC", name: "Tesla", resident_id: 1, onboarding_expires_at: inMinutes(9.5) }]} onExpired={vi.fn()} />
    );

    expect(screen.getByText("9:30")).toBeInTheDocument();
    expect(screen.getByText(/Start charging with your new card within/)).toBeInTheDocument();
    expect(screen.getByText(/Tesla is added to your account/)).toBeInTheDocument();
    expect(screen.getByText(/within 10 minutes, the card is offboarded/)).toBeInTheDocument();
    expect(screen.getByRole("alert").querySelector(".anticon-field-time")).toBeInTheDocument();
  });

  it("shows nothing for cards that are not on trial", () => {
    const { container } = renderWithProviders(
      <CardTrialAlert cards={[{ rfid: "04AABBCC", name: "Tesla", resident_id: 1, onboarding_expires_at: null }, { rfid: "04DDEEFF", name: "Zoe", resident_id: 1 }]} onExpired={vi.fn()} />
    );

    expect(container.querySelector(".ant-alert")).toBeNull();
  });

  it("asks to load the cards again when the time is up", async () => {
    const onExpired = vi.fn();
    renderWithProviders(
      <CardTrialAlert cards={[{ rfid: "04AABBCC", name: "Tesla", resident_id: 1, onboarding_expires_at: inMinutes(-1) }]} onExpired={onExpired} />
    );

    await waitFor(() => expect(onExpired).toHaveBeenCalled());
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});
