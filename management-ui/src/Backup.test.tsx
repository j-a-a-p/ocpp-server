import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import BackupCard from "./components/BackupCard";
import { json, mockFetch } from "./test/mockFetch";
import { renderWithProviders } from "./test/render";

const backupFile = () =>
  new Response("SQLite format 3", {
    status: 200,
    headers: { "Content-Type": "application/vnd.sqlite3", "Content-Disposition": 'attachment; filename="cloud-20261206-153202.db"' },
  });

let createObjectURL: ReturnType<typeof vi.fn>;
let revokeObjectURL: ReturnType<typeof vi.fn>;
let click: ReturnType<typeof vi.spyOn>;

beforeEach(() => {
  vi.spyOn(console, "error").mockImplementation(() => {});
  createObjectURL = vi.fn(() => "blob:backup");
  revokeObjectURL = vi.fn();
  Object.assign(URL, { createObjectURL, revokeObjectURL });
  click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
});

afterEach(() => {
  click.mockRestore();
});

describe("BackupCard", () => {
  it("generates the backup and downloads it under the name the server gives", async () => {
    const fetchMock = mockFetch({ "POST /backup/": () => backupFile() });
    renderWithProviders(<BackupCard />);

    await userEvent.click(screen.getByRole("button", { name: /Create and download backup/ }));

    expect(await screen.findByText("Backup downloaded: cloud-20261206-153202.db")).toBeInTheDocument();
    const [url, init] = fetchMock.mock.calls[0];
    expect(String(url)).toContain("/backup/");
    expect(init?.method).toBe("POST");
    expect(init?.credentials).toBe("include");
    expect(createObjectURL).toHaveBeenCalledTimes(1);
    expect(click).toHaveBeenCalledTimes(1);
    const link = click.mock.contexts[0] as HTMLAnchorElement;
    expect(link.download).toBe("cloud-20261206-153202.db");
    expect(revokeObjectURL).toHaveBeenCalledWith("blob:backup");
  });

  it("shows the reason when the backup is refused and downloads nothing", async () => {
    mockFetch({ "POST /backup/": json({ detail: "The backup could not be created." }, 500) });
    renderWithProviders(<BackupCard />);

    await userEvent.click(screen.getByRole("button", { name: /Create and download backup/ }));

    expect(await screen.findByText("The backup could not be created.")).toBeInTheDocument();
    expect(click).not.toHaveBeenCalled();
    await waitFor(() => expect(screen.getByRole("button", { name: /Create and download backup/ })).toBeEnabled());
  });
});
