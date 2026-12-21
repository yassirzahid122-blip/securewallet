import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";

import type { Notice } from "./api";
import { Bell } from "./live";

const notice = (at: string, amount: number): Notice => ({
  kind: "money_received",
  at,
  amount,
  name: "Sara B.",
  wallet_id: 2,
});

beforeEach(() => localStorage.clear());

it("counts what's new since the bell was last opened, then opens a notice", async () => {
  localStorage.setItem("securewallet.noticesSeen", "2026-12-21T10:00:00.000Z");
  const go = vi.fn();
  render(
    <Bell
      notices={[notice("2026-12-21T11:00:00Z", 25_000), notice("2026-12-21T10:30:00Z", 100), notice("2026-12-21T09:00:00Z", 5)]}
      go={go}
    />,
  );

  const bell = screen.getByRole("button", { name: "Notifications, 2 new" });
  await userEvent.click(bell);
  expect(screen.getByRole("button", { name: "Notifications" })).toHaveAttribute("aria-expanded", "true");

  await userEvent.click(screen.getByText("Sara B. sent you 250.00 MAD"));
  expect(go).toHaveBeenCalledWith({ page: "account", id: 2 });
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});

it("says so when there's nothing yet", async () => {
  render(<Bell notices={[]} go={vi.fn()} />);
  await userEvent.click(screen.getByRole("button", { name: "Notifications" }));
  expect(screen.getByText(/Nothing yet/)).toBeInTheDocument();
});
