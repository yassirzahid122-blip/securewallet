import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";

import type { Api, Check, HistoryItem, User, Wallet } from "./api";
import { DashboardPage } from "./DashboardPage";
import { UiProvider } from "./ui";

const user: User = { id: 1, full_name: "Ali Alaoui", email: "ali@example.com", two_factor_enabled: false, is_admin: false, role: "user" };
const base = {
  currency: "MAD",
  status: "active",
  created_at: "2026-01-01T00:00:00Z",
  daily_limit: 2_000_000,
  sent_today: 0,
  goal_amount: null,
  goal_on: null,
};
const accounts: Wallet[] = [
  { ...base, id: 2, account_type: "checking", nickname: "Everyday", balance: 1_250_000 },
  { ...base, id: 7, account_type: "savings", nickname: "Trip to Japan", balance: 300_050 },
];
const now = Date.now();
const histories: Record<number, HistoryItem[]> = {
  2: [
    {
      entry_id: 11,
      transfer_id: 5,
      kind: "transfer_out",
      amount: -100_000,
      counterparty_wallet_id: 7,
      counterparty_name: "Ali A.",
      note: "Monthly saving",
      created_at: new Date(now - 60_000).toISOString(),
    },
  ],
  7: [
    {
      entry_id: 12,
      transfer_id: 5,
      kind: "transfer_in",
      amount: 100_000,
      counterparty_wallet_id: 2,
      counterparty_name: "Ali A.",
      note: "Monthly saving",
      created_at: new Date(now - 60_000).toISOString(),
    },
  ],
};
const pending: Check = {
  id: 3,
  wallet_id: 2,
  amount: 125_000,
  status: "pending",
  rejection_reason: null,
  created_at: new Date(now).toISOString(),
  reviewed_at: null,
};

function renderPage(parts: object = {}) {
  const go = vi.fn();
  const api = {
    wallets: vi.fn().mockResolvedValue(accounts),
    history: vi.fn((id: number) => Promise.resolve(histories[id] ?? [])),
    checks: vi.fn().mockResolvedValue([pending]),
    ...parts,
  } as unknown as Api;
  render(
    <UiProvider>
      <DashboardPage api={api} user={user} go={go} />
    </UiProvider>,
  );
  return { go, api };
}

beforeEach(() => localStorage.clear());

it("adds up every account, in centimes", async () => {
  renderPage();

  expect(await screen.findByRole("heading", { level: 1, name: /, Ali$/ })).toBeInTheDocument();
  // 12,500.00 + 3,000.50
  expect(screen.getAllByLabelText("15,500.50 MAD")[0]).toBeInTheDocument();
  const list = screen.getByRole("region", { name: "Your accounts" });
  expect(within(list).getByText("Everyday")).toBeInTheDocument();
  expect(within(list).getByText("Savings, no. 0007")).toBeInTheDocument();
});

it("opens an account's page", async () => {
  const { go } = renderPage();

  const list = await screen.findByRole("region", { name: "Your accounts" });
  await userEvent.click(within(list).getByRole("button", { name: /Trip to Japan/ }));

  expect(go).toHaveBeenCalledWith({ page: "account", id: 7 });
});

it("shows moves between your own accounts by name, and the check being reviewed", async () => {
  renderPage();

  expect(await screen.findByRole("button", { name: /To Trip to Japan/ })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /From Everyday/ })).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "1 check being reviewed" })).toBeInTheDocument();
});

it("opens a savings account with a name", async () => {
  const opened: Wallet = { ...base, id: 9, account_type: "savings", nickname: "New car", balance: 0 };
  const openAccount = vi.fn().mockResolvedValue(opened);
  const { go } = renderPage({ openAccount });

  await userEvent.click(await screen.findByRole("button", { name: "Open an account" }));
  await userEvent.click(screen.getByRole("radio", { name: /Savings/ }));
  await userEvent.type(screen.getByLabelText(/Name/), "New car");
  await userEvent.click(screen.getByRole("button", { name: "Open savings account" }));

  expect(openAccount).toHaveBeenCalledWith("savings", "New car");
  expect(go).toHaveBeenCalledWith({ page: "account", id: 9 });
});
