import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import dayjs from "dayjs";
import { beforeEach, describe, expect, it, vi } from "vitest";
import PricingStrategiesCard from "./components/PricingStrategiesCard";
import { json, mockFetch, requests } from "./test/mockFetch";
import { renderWithProviders } from "./test/render";

const strategy = (code: string, enabled: boolean, in_use: boolean, scheduled_from: string | null = null) => ({
  code,
  enabled,
  in_use,
  scheduled_from,
  updated_at: "2026-11-01T08:00:00",
});

const sw = (id: number, strategy: string, start_date: string, status: "past" | "current" | "scheduled") => ({
  id,
  strategy,
  start_date,
  status,
  created: "2026-11-01T08:00:00",
});

const strategies = [strategy("normaal_dal", true, true), strategy("day_ahead_15min", true, false)];
const schedule = [sw(1, "normaal_dal", "2000-01-01", "current")];

const inThreeDays = dayjs().add(3, "day").format("YYYY-MM-DD");

// The schedule is listed first: "GET /pricing-strategies/" would also match "GET /pricing-strategies/schedule".
const routes = (overrides: Record<string, Response | ((url: string, init?: RequestInit) => Response)> = {}) => ({
  "GET /pricing-strategies/schedule": json(schedule),
  "GET /pricing-strategies/": json(strategies),
  ...overrides,
});

beforeEach(() => {
  vi.spyOn(console, "error").mockImplementation(() => {});
});

describe("PricingStrategiesCard: switching strategies on and off", () => {
  it("lists the strategies with their state and marks the one in use", async () => {
    mockFetch(routes());

    renderWithProviders(<PricingStrategiesCard />);

    expect(await screen.findByRole("switch", { name: "Normaal and dal active" })).toBeChecked();
    expect(screen.getByRole("switch", { name: "Day ahead 15 min active" })).toBeChecked();
    expect(screen.getAllByText("In use").length).toBeGreaterThan(0);
  });

  it("cannot switch off the strategy that is in use", async () => {
    mockFetch(routes());

    renderWithProviders(<PricingStrategiesCard />);

    expect(await screen.findByRole("switch", { name: "Normaal and dal active" })).toBeDisabled();
    expect(screen.getByRole("switch", { name: "Day ahead 15 min active" })).toBeEnabled();
  });

  it("shows the day a scheduled switch starts and cannot switch that strategy off", async () => {
    mockFetch(routes({
      "GET /pricing-strategies/": json([strategy("normaal_dal", true, true), strategy("day_ahead_15min", true, false, inThreeDays)]),
    }));

    renderWithProviders(<PricingStrategiesCard />);

    expect(await screen.findByText(`From ${inThreeDays}`)).toBeInTheDocument();
    expect(screen.getByRole("switch", { name: "Day ahead 15 min active" })).toBeDisabled();
  });

  it("deactivates a strategy and reads the strategies again", async () => {
    let deactivated = false;
    const fetchMock = mockFetch(routes({
      "GET /pricing-strategies/": () => json([strategies[0], strategy("day_ahead_15min", !deactivated, false)]),
      "PUT /pricing-strategies/day_ahead_15min": () => {
        deactivated = true;
        return json(strategy("day_ahead_15min", false, false));
      },
    }));
    renderWithProviders(<PricingStrategiesCard />);

    await userEvent.click(await screen.findByRole("switch", { name: "Day ahead 15 min active" }));

    expect(await screen.findByText("Day ahead 15 min deactivated")).toBeInTheDocument();
    const put = fetchMock.mock.calls.find(([, init]) => init?.method === "PUT")!;
    expect(JSON.parse(String(put[1]?.body))).toEqual({ enabled: false });
    await waitFor(() => expect(screen.getByRole("switch", { name: "Day ahead 15 min active" })).not.toBeChecked());
  });

  it("activates a strategy that is off", async () => {
    let activated = false;
    mockFetch(routes({
      "GET /pricing-strategies/": () => json([strategies[0], strategy("day_ahead_15min", activated, false)]),
      "PUT /pricing-strategies/day_ahead_15min": () => {
        activated = true;
        return json(strategy("day_ahead_15min", true, false));
      },
    }));
    renderWithProviders(<PricingStrategiesCard />);

    await userEvent.click(await screen.findByRole("switch", { name: "Day ahead 15 min active" }));

    expect(await screen.findByText("Day ahead 15 min activated")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole("switch", { name: "Day ahead 15 min active" })).toBeChecked());
  });

  it("shows the reason when the server refuses the change and keeps the switch as it was", async () => {
    mockFetch(routes({ "PUT /pricing-strategies/day_ahead_15min": json({ detail: "This pricing strategy is in use or scheduled." }, 409) }));
    renderWithProviders(<PricingStrategiesCard />);

    await userEvent.click(await screen.findByRole("switch", { name: "Day ahead 15 min active" }));

    expect(await screen.findByText("This pricing strategy is in use or scheduled.")).toBeInTheDocument();
    expect(screen.getByRole("switch", { name: "Day ahead 15 min active" })).toBeChecked();
  });

  it("tells the user when the strategies cannot be loaded", async () => {
    mockFetch(routes({ "GET /pricing-strategies/": json({}, 500) }));

    renderWithProviders(<PricingStrategiesCard />);

    expect(await screen.findByText("Failed to load the pricing strategies.")).toBeInTheDocument();
  });

  it("tells the user when the schedule cannot be loaded", async () => {
    mockFetch(routes({ "GET /pricing-strategies/schedule": json({}, 500) }));

    renderWithProviders(<PricingStrategiesCard />);

    expect(await screen.findByText("Failed to load the pricing strategies.")).toBeInTheDocument();
  });
});

describe("PricingStrategiesCard: the schedule", () => {
  const history = [
    sw(4, "day_ahead_15min", inThreeDays, "scheduled"),
    sw(3, "normaal_dal", "2026-11-20", "current"),
    sw(2, "day_ahead_15min", "2026-11-10", "past"),
    sw(1, "normaal_dal", "2000-01-01", "past"),
  ];

  const scheduleRows = () =>
    within(screen.getAllByRole("table")[0])
      .getAllByRole("row")
      .slice(1)
      .map((row) => within(row).getAllByRole("cell").map((cell) => cell.textContent));

  it("lists every switch with its first day, strategy and status", async () => {
    mockFetch(routes({ "GET /pricing-strategies/schedule": json(history) }));

    renderWithProviders(<PricingStrategiesCard />);
    await screen.findByRole("switch", { name: "Normaal and dal active" });

    expect(scheduleRows().map((row) => row.slice(0, 3))).toEqual([
      [inThreeDays, "Day ahead 15 min", "Scheduled"],
      ["2026-11-20", "Normaal and dal", "In use"],
      ["2026-11-10", "Day ahead 15 min", "Past"],
      ["Start", "Normaal and dal", "Past"],
    ]);
    expect(screen.getByText("Today Normaal and dal is in use.")).toBeInTheDocument();
  });

  it("offers to cancel only the scheduled switches", async () => {
    mockFetch(routes({ "GET /pricing-strategies/schedule": json(history) }));

    renderWithProviders(<PricingStrategiesCard />);
    await screen.findByRole("switch", { name: "Normaal and dal active" });

    expect(screen.getAllByRole("button", { name: "Cancel" })).toHaveLength(1);
  });

  it("cancels a scheduled switch after a confirmation and reads the schedule again", async () => {
    let cancelled = false;
    const fetchMock = mockFetch(routes({
      "GET /pricing-strategies/schedule": () => json(cancelled ? history.slice(1) : history),
      "DELETE /pricing-strategies/schedule/4": () => {
        cancelled = true;
        return new Response(null, { status: 204 });
      },
    }));
    renderWithProviders(<PricingStrategiesCard />);
    await screen.findByRole("switch", { name: "Normaal and dal active" });

    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(requests(fetchMock).filter((request) => request.startsWith("DELETE"))).toEqual([]);
    await userEvent.click(await screen.findByRole("button", { name: "Cancel switch" }));

    expect(await screen.findByText("Scheduled switch cancelled")).toBeInTheDocument();
    expect(requests(fetchMock).filter((request) => request.startsWith("DELETE"))).toHaveLength(1);
    await waitFor(() => expect(screen.queryByRole("button", { name: "Cancel" })).not.toBeInTheDocument());
  });

  it("shows the reason when a switch cannot be cancelled", async () => {
    mockFetch(routes({
      "GET /pricing-strategies/schedule": json(history),
      "DELETE /pricing-strategies/schedule/4": json({ detail: "This switch has started already and cannot be cancelled." }, 409),
    }));
    renderWithProviders(<PricingStrategiesCard />);
    await screen.findByRole("switch", { name: "Normaal and dal active" });

    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    await userEvent.click(await screen.findByRole("button", { name: "Cancel switch" }));

    expect(await screen.findByText("This switch has started already and cannot be cancelled.")).toBeInTheDocument();
  });
});

describe("PricingStrategiesCard: scheduling a switch", () => {
  const chooseDayAhead = async () => {
    await userEvent.click(screen.getByRole("combobox"));
    await userEvent.click(await screen.findByText("Day ahead 15 min", { selector: ".ant-select-item-option-content" }));
  };

  it("sends the strategy and the first day and reads the schedule again", async () => {
    const fetchMock = mockFetch(routes({
      "POST /pricing-strategies/schedule": json(sw(2, "day_ahead_15min", inThreeDays, "scheduled"), 201),
    }));
    renderWithProviders(<PricingStrategiesCard />);
    await screen.findByRole("switch", { name: "Normaal and dal active" });

    await chooseDayAhead();
    await userEvent.type(screen.getByPlaceholderText("Select first day"), `${inThreeDays}{Enter}`);
    await userEvent.click(screen.getByRole("button", { name: "Schedule switch" }));

    expect(await screen.findByText(`Day ahead 15 min scheduled from ${inThreeDays}`)).toBeInTheDocument();
    const post = fetchMock.mock.calls.find(([, init]) => init?.method === "POST")!;
    expect(JSON.parse(String(post[1]?.body))).toEqual({ strategy: "day_ahead_15min", start_date: inThreeDays });
    await waitFor(() =>
      expect(requests(fetchMock).filter((request) => request.startsWith("GET") && request.endsWith("/pricing-strategies/schedule"))).toHaveLength(2)
    );
  });

  it("only offers the strategies that are active", async () => {
    mockFetch(routes({ "GET /pricing-strategies/": json([strategies[0], strategy("day_ahead_15min", false, false)]) }));
    renderWithProviders(<PricingStrategiesCard />);
    await screen.findByRole("switch", { name: "Normaal and dal active" });

    await userEvent.click(screen.getByRole("combobox"));

    expect(await screen.findByText("Normaal and dal", { selector: ".ant-select-item-option-content" })).toBeInTheDocument();
    expect(screen.queryByText("Day ahead 15 min", { selector: ".ant-select-item-option-content" })).not.toBeInTheDocument();
  });

  it("does not send a switch without a strategy and a day", async () => {
    const fetchMock = mockFetch(routes());
    renderWithProviders(<PricingStrategiesCard />);
    await screen.findByRole("switch", { name: "Normaal and dal active" });

    await userEvent.click(screen.getByRole("button", { name: "Schedule switch" }));

    expect(await screen.findByText("Please choose a strategy")).toBeInTheDocument();
    expect(screen.getByText("Please choose the first day")).toBeInTheDocument();
    expect(requests(fetchMock).filter((request) => request.startsWith("POST"))).toEqual([]);
  });

  it("does not take today or an earlier day: the first day is tomorrow", async () => {
    const fetchMock = mockFetch(routes());
    renderWithProviders(<PricingStrategiesCard />);
    await screen.findByRole("switch", { name: "Normaal and dal active" });

    await chooseDayAhead();
    await userEvent.type(screen.getByPlaceholderText("Select first day"), `${dayjs().format("YYYY-MM-DD")}{Enter}`);
    await userEvent.click(screen.getByRole("button", { name: "Schedule switch" }));

    expect(await screen.findByText("Please choose the first day")).toBeInTheDocument();
    expect(requests(fetchMock).filter((request) => request.startsWith("POST"))).toEqual([]);
  });

  it("shows the reason when the server refuses the switch", async () => {
    mockFetch(routes({
      "POST /pricing-strategies/schedule": json({ detail: "This pricing strategy is already in use the day before that day." }, 409),
    }));
    renderWithProviders(<PricingStrategiesCard />);
    await screen.findByRole("switch", { name: "Normaal and dal active" });

    await chooseDayAhead();
    await userEvent.type(screen.getByPlaceholderText("Select first day"), `${inThreeDays}{Enter}`);
    await userEvent.click(screen.getByRole("button", { name: "Schedule switch" }));

    expect(await screen.findByText("This pricing strategy is already in use the day before that day.")).toBeInTheDocument();
  });
});
