import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import DevicesCard from "./DevicesCard";
import { useAuth } from "../contexts/AuthContext";
import { json, mockFetch, requests } from "../test/mockFetch";
import { renderWithProviders } from "../test/render";

vi.mock("../contexts/AuthContext", () => ({ useAuth: vi.fn() }));

const logout = vi.fn(async () => {});

const devices = [
  { id: 2, device_name: "Chrome on Windows", created: "2026-12-06T09:00:00", last_used_at: "2026-12-06T10:30:00", is_current: true },
  { id: 1, device_name: "Safari on iPhone", created: "2026-11-01T08:00:00", last_used_at: "2026-12-05T18:00:00", is_current: false },
];

const confirmSignOut = async (name: string) => {
  await userEvent.click(await screen.findByRole("button", { name: `Sign out ${name}` }));
  await userEvent.click(await screen.findByRole("button", { name: "Sign out" }));
};

beforeEach(() => {
  vi.spyOn(console, "error").mockImplementation(() => {});
  logout.mockClear();
  vi.mocked(useAuth).mockReturnValue({
    isAuthenticated: true,
    isLoading: false,
    serverAvailable: true,
    noAccess: false,
    checkAuth: async () => {},
    logout,
  });
});

describe("DevicesCard", () => {
  it("lists the devices and marks this one", async () => {
    mockFetch({ "GET /auth/sessions": json(devices) });

    renderWithProviders(<DevicesCard />);

    expect(await screen.findByText("Chrome on Windows")).toBeInTheDocument();
    expect(screen.getByText("Safari on iPhone")).toBeInTheDocument();
    expect(screen.getByText("This device")).toBeInTheDocument();
    expect(screen.getByText("Phones and computers that are signed in to your account.")).toBeInTheDocument();
  });

  it("signs out another device and leaves this one", async () => {
    let remaining = devices;
    const fetchMock = mockFetch({
      "GET /auth/sessions": () => json(remaining),
      "DELETE /auth/sessions/1": () => {
        remaining = devices.filter((device) => device.id !== 1);
        return json({ message: "Signed out" });
      },
    });
    renderWithProviders(<DevicesCard />);
    await screen.findByText("Safari on iPhone");

    await confirmSignOut("Safari on iPhone");

    expect(await screen.findByText("Safari on iPhone was signed out")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Sign out Safari on iPhone" })).not.toBeInTheDocument();
    expect(screen.getByText("Chrome on Windows")).toBeInTheDocument();
    expect(logout).not.toHaveBeenCalled();
    expect(requests(fetchMock)).toEqual(expect.arrayContaining([expect.stringMatching(/DELETE .*\/auth\/sessions\/1$/)]));
  });

  it("signs out this device through the normal logout", async () => {
    const fetchMock = mockFetch({ "GET /auth/sessions": json(devices) });
    renderWithProviders(<DevicesCard />);
    await screen.findByText("This device");

    await confirmSignOut("Chrome on Windows");

    expect(logout).toHaveBeenCalledOnce();
    expect(requests(fetchMock).some((request) => request.startsWith("DELETE"))).toBe(false);
  });

  it("shows the reason when signing out fails", async () => {
    mockFetch({
      "GET /auth/sessions": json(devices),
      "DELETE /auth/sessions/1": json({ detail: "Device not found" }, 404),
    });
    renderWithProviders(<DevicesCard />);
    await screen.findByText("Safari on iPhone");

    await confirmSignOut("Safari on iPhone");

    expect(await screen.findByText("Device not found")).toBeInTheDocument();
    expect(screen.getByText("Safari on iPhone")).toBeInTheDocument();
  });
});
