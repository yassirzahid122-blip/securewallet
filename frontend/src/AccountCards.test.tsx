import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";

import { GoalCard, LimitCard, StatementsCard } from "./AccountCards";
import { AdminLimits } from "./AdminLimits";
import type { Api, Wallet } from "./api";
import { thisMonth } from "./dates";

const wallet: Wallet = {
  id: 7,
  currency: "MAD",
  account_type: "savings",
  nickname: "Trip",
  status: "active",
  created_at: "2026-01-01T00:00:00Z",
  balance: 300_000,
  daily_limit: 2_000_000,
  sent_today: 500_000,
  goal_amount: null,
  goal_on: null,
};

it("shows what's left of the daily limit", () => {
  render(<LimitCard wallet={wallet} />);
  expect(screen.getByLabelText("15,000.00 MAD")).toBeInTheDocument();
  expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "25");
});

it("shows progress to a goal and what it takes each month", () => {
  const inSixMonths = new Date(Date.now() + 200 * 86_400_000).toISOString().slice(0, 10);
  render(<GoalCard api={{} as Api} wallet={{ ...wallet, goal_amount: 900_000, goal_on: inSixMonths }} onChanged={vi.fn()} />);
  expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "33");
  expect(screen.getByText(/to go by/)).toHaveTextContent("a month");
});

it("sets a goal", async () => {
  const setGoal = vi.fn().mockResolvedValue(wallet);
  const onChanged = vi.fn();
  render(<GoalCard api={{ setGoal } as unknown as Api} wallet={wallet} onChanged={onChanged} />);

  await userEvent.click(screen.getByRole("button", { name: "Set a goal" }));
  await userEvent.type(screen.getByLabelText("Target in MAD"), "15000");
  await userEvent.click(screen.getByRole("button", { name: "Save goal" }));

  expect(setGoal).toHaveBeenCalledWith(7, 1_500_000, null);
  expect(onChanged).toHaveBeenCalled();
});

it("downloads the chosen month's PDF statement", async () => {
  const statement = vi.fn().mockResolvedValue(new Blob(["%PDF"], { type: "application/pdf" }));
  URL.createObjectURL = vi.fn(() => "blob:statement");
  URL.revokeObjectURL = vi.fn();
  render(<StatementsCard api={{ statement } as unknown as Api} wallet={wallet} />);

  await userEvent.click(screen.getByRole("button", { name: "Download PDF" }));

  expect(statement).toHaveBeenCalledWith(7, thisMonth());
});

it("lets an admin set an account's limit and go back to the standard one", async () => {
  const setDailyLimit = vi
    .fn()
    .mockResolvedValueOnce({ id: 2, daily_limit: 5_000_000, custom: true })
    .mockResolvedValueOnce({ id: 2, daily_limit: 2_000_000, custom: false });
  render(<AdminLimits api={{ setDailyLimit } as unknown as Api} />);

  await userEvent.type(screen.getByLabelText("Account number"), "2");
  await userEvent.type(screen.getByLabelText("New limit in MAD"), "50000");
  await userEvent.click(screen.getByRole("button", { name: "Set the limit" }));
  expect(await screen.findByRole("status")).toHaveTextContent("can now send 50,000.00 MAD a day");

  await userEvent.click(screen.getByRole("button", { name: "Back to the standard limit" }));
  expect(setDailyLimit).toHaveBeenLastCalledWith(2, null);
  expect(await screen.findByRole("status")).toHaveTextContent("the standard limit");
});
