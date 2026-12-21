import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";

import { type Api, ApiError, type MoneyRequest, type Payee, type Schedule, type Wallet } from "./api";
import { PaymentsPage } from "./PaymentsPage";
import { withSaved } from "./TransferPage";

const base = {
  currency: "MAD",
  status: "active",
  created_at: "2026-01-01T00:00:00Z",
  daily_limit: 2_000_000,
  sent_today: 0,
  goal_amount: null,
  goal_on: null,
};
const everyday: Wallet = { ...base, id: 2, account_type: "checking", nickname: "Everyday", balance: 500_000 };
const savings: Wallet = { ...base, id: 7, account_type: "savings", nickname: "Trip", balance: 10_000 };
const landlord: Payee = { id: 1, wallet_id: 12, nickname: "Landlord", name: "Karim T.", created_at: "2026-01-01" };

const request = (over: Partial<MoneyRequest>): MoneyRequest => ({
  id: 1,
  direction: "incoming",
  requester_name: "Sara B.",
  payer_name: "Ali A.",
  to_wallet_id: 9,
  amount: 15_000,
  note: "Dinner",
  status: "pending",
  transfer_id: null,
  created_at: "2026-12-01T10:00:00Z",
  resolved_at: null,
  ...over,
});

function setup(extra: Record<string, unknown>, tab?: "requests" | "scheduled" | "payees") {
  const api = {
    wallets: vi.fn().mockResolvedValue([everyday, savings]),
    payees: vi.fn().mockResolvedValue([landlord]),
    requests: vi.fn().mockResolvedValue([]),
    schedules: vi.fn().mockResolvedValue([]),
    ...extra,
  } as unknown as Api;
  render(<PaymentsPage api={api} tab={tab} />);
  return api;
}

it("pays a request from the account chosen, then reloads", async () => {
  const payRequest = vi.fn().mockResolvedValue(request({ status: "paid" }));
  const requests = vi.fn().mockResolvedValueOnce([request({})]).mockResolvedValue([request({ status: "paid" })]);
  setup({ requests, payRequest });

  await userEvent.click(await screen.findByRole("button", { name: "Pay 150.00 MAD" }));

  expect(payRequest).toHaveBeenCalledWith(1, 2); // the checking account by default
  expect(await screen.findByText("Paid")).toBeInTheDocument();
});

it("shows why a request can't be paid", async () => {
  const payRequest = vi.fn().mockRejectedValue(new ApiError(409, "insufficient_funds", "Insufficient funds"));
  setup({ requests: vi.fn().mockResolvedValue([request({})]), payRequest });

  await userEvent.click(await screen.findByRole("button", { name: "Pay 150.00 MAD" }));

  expect(await screen.findByRole("alert")).toHaveTextContent("Insufficient funds");
});

it("asks someone for money", async () => {
  const askForMoney = vi.fn().mockResolvedValue(request({ direction: "outgoing", payer_name: "Sara B." }));
  setup({ askForMoney });

  await userEvent.type(await screen.findByLabelText("Their account number"), "861");
  await userEvent.type(screen.getByLabelText("Amount in MAD"), "150");
  await userEvent.type(screen.getByLabelText(/Note/), "Dinner");
  await userEvent.click(screen.getByRole("button", { name: "Send request" }));

  expect(askForMoney).toHaveBeenCalledWith(2, 861, 15_000, "Dinner");
});

it("lists scheduled transfers by payee nickname, with the reason a run failed", async () => {
  const schedule: Schedule = {
    id: 3,
    from_wallet_id: 2,
    to_wallet_id: 12,
    amount: 400_000,
    note: "Rent",
    frequency: "monthly",
    status: "active",
    next_run_on: "2027-01-02",
    created_at: "2026-11-01T00:00:00Z",
    runs: [{ run_on: "2026-12-02", status: "failed", transfer_id: null, error: "insufficient_funds" }],
  };
  const cancelSchedule = vi.fn().mockResolvedValue({ ...schedule, status: "cancelled" });
  setup({ schedules: vi.fn().mockResolvedValue([schedule]), cancelSchedule }, "scheduled");

  expect(await screen.findByText("To Landlord")).toBeInTheDocument();
  expect(screen.getByText(/Every month, next on 2 January 2027/)).toBeInTheDocument();
  expect(screen.getByText(/there wasn't enough money in the account/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(cancelSchedule).toHaveBeenCalledWith(3);
});

it("schedules a monthly payment to a payee", async () => {
  const schedule = vi.fn().mockResolvedValue({ amount: 400_000 });
  setup({ schedule }, "scheduled");

  await userEvent.selectOptions(await screen.findByLabelText("To"), "12");
  await userEvent.type(screen.getByLabelText("Amount in MAD"), "4000");
  await userEvent.click(screen.getByRole("button", { name: "Schedule it" }));

  expect(schedule).toHaveBeenCalledWith(2, 12, 400_000, "monthly", expect.stringMatching(/^\d{4}-\d{2}-\d{2}$/), "");
});

it("removes a payee only after a second, named confirmation", async () => {
  const removePayee = vi.fn().mockResolvedValue(undefined);
  setup({ removePayee }, "payees");

  const row = (await screen.findByText("Landlord")).closest("li") as HTMLElement;
  expect(within(row).getByText("Karim T., account 0012")).toBeInTheDocument();
  await userEvent.click(within(row).getByRole("button", { name: "Remove Landlord" }));
  expect(removePayee).not.toHaveBeenCalled();
  await userEvent.click(within(row).getByRole("button", { name: "Remove Landlord" }));
  expect(removePayee).toHaveBeenCalledWith(1);
});

it("puts saved payees first on the transfer page, without repeating anyone", () => {
  const saved = [{ walletId: 12, name: "Landlord" }];
  const recent = [
    { walletId: 12, name: "Karim T." },
    { walletId: 861, name: "Sara B." },
  ];
  expect(withSaved(saved, recent)).toEqual([
    { walletId: 12, name: "Landlord" },
    { walletId: 861, name: "Sara B." },
  ]);
});
