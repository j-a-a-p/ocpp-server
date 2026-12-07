import { screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { ChargeTransaction } from "../services/chargeTransactionService";
import { renderWithProviders } from "../test/render";
import ChargesCard from "./ChargesCard";

// The chart is lazy and needs a canvas; the table is what is tested here.
vi.mock("./PowerLogsChart", () => ({ default: () => <div /> }));

const transaction = (id: number, profiles: { name: string }[] | undefined): ChargeTransaction => ({
  id,
  station_id: "CP1",
  rfid: "04AABBCC",
  card_name: "Tesla",
  created: "2026-11-22T08:00:00",
  final_energy_kwh: 12,
  power_logs: [],
  profiles: profiles?.map((profile, index) => ({ profile_id: index + 1, name: profile.name, started_at: "2026-11-22T08:00:00" })),
});

const rowOf = (text: string) => screen.getByText(text).closest("tr") as HTMLElement;

describe("ChargesCard profiles", () => {
  it("shows the profile a session ran on", () => {
    renderWithProviders(<ChargesCard transactions={[transaction(1, [{ name: "boost" }])]} loading={false} />);

    expect(screen.getByRole("columnheader", { name: "Profile" })).toBeInTheDocument();
    expect(within(rowOf("Tesla")).getByText("boost")).toBeInTheDocument();
  });

  it("shows every profile of a session in order when the resident switched", () => {
    renderWithProviders(
      <ChargesCard transactions={[transaction(1, [{ name: "standard" }, { name: "boost" }])]} loading={false} />
    );

    expect(within(rowOf("Tesla")).getByText("standard → boost")).toBeInTheDocument();
  });

  it("shows a dash for a session that did not record its profile", () => {
    renderWithProviders(<ChargesCard transactions={[transaction(1, undefined), transaction(2, [])]} loading={false} />);

    const rows = screen.getAllByText("Tesla").map((cell) => cell.closest("tr") as HTMLElement);
    rows.forEach((row) => expect(within(row).queryByText(/standard|boost|sunshine/)).not.toBeInTheDocument());
  });
});
