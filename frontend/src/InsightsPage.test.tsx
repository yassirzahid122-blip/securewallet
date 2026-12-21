import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";

import type { Api } from "./api";
import { monthLabel, shiftMonth, thisMonth } from "./dates";
import { InsightsPage } from "./InsightsPage";

const month = (m: string) => ({
  month: m,
  money_in: 1_050_000,
  money_out: 450_000,
  categories: [
    { name: "Housing", amount: 400_000, count: 1 },
    { name: "Food and drink", amount: 50_000, count: 2 },
  ],
});

it("shows the month's categories with their share, and moves between months", async () => {
  const insights = vi.fn((m: string) => Promise.resolve(month(m)));
  render(<InsightsPage api={{ insights } as unknown as Api} />);

  expect(await screen.findByText("Housing")).toBeInTheDocument();
  expect(screen.getByText("1 payment, 89%")).toBeInTheDocument();
  expect(screen.getByText("2 payments, 11%")).toBeInTheDocument();
  expect(screen.getByText("Left over")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Next month" })).toBeDisabled(); // no future months

  await userEvent.click(screen.getByRole("button", { name: "Previous month" }));
  expect(insights).toHaveBeenLastCalledWith(shiftMonth(thisMonth(), -1));
  expect(await screen.findByText(monthLabel(shiftMonth(thisMonth(), -1)))).toBeInTheDocument();
});

it("says so when nothing went out", async () => {
  const insights = vi.fn().mockResolvedValue({ month: thisMonth(), money_in: 0, money_out: 0, categories: [] });
  render(<InsightsPage api={{ insights } as unknown as Api} />);

  expect(await screen.findByText(/No money went out/)).toBeInTheDocument();
});
