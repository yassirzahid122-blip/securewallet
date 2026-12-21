import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";

import type { Api, HistoryItem, Wallet } from "./api";
import { UiProvider } from "./ui";
import { WalletPage } from "./WalletPage";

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
  { ...base, id: 860, account_type: "checking", nickname: "Everyday", balance: 47_450 },
  { ...base, id: 870, account_type: "savings", nickname: "Trip to Japan", balance: 20_000 },
];
const now = Date.now();
const history: HistoryItem[] = [
  {
    entry_id: 2,
    transfer_id: 41,
    kind: "transfer_out",
    amount: -2_550,
    counterparty_wallet_id: 861,
    counterparty_name: "Sara B.",
    note: "Dinner at Café Clock",
    created_at: new Date(now - 3_600_000).toISOString(),
  },
  {
    entry_id: 1,
    transfer_id: 40,
    kind: "deposit",
    amount: 50_000,
    counterparty_wallet_id: null,
    counterparty_name: null,
    note: "Salary",
    created_at: new Date(now - 5 * 86_400_000).toISOString(),
  },
];

const go = vi.fn();

function renderPage() {
  const api = {
    wallets: vi.fn().mockResolvedValue(accounts),
    history: vi.fn().mockResolvedValue(history),
  } as unknown as Api;
  render(
    <UiProvider>
      <WalletPage api={api} walletId={860} go={go} />
    </UiProvider>,
  );
}

beforeEach(() => localStorage.clear());

it("shows the account's name, balance and chart", async () => {
  renderPage();

  expect(await screen.findByRole("heading", { level: 1, name: "Everyday" })).toBeInTheDocument();
  expect(screen.getByText("Checking account, no. 0860")).toBeInTheDocument();
  expect(screen.getAllByLabelText("474.50 MAD")[0]).toBeInTheDocument();
  expect(screen.getByRole("img", { name: /Balance over the last 30 days/ })).toBeInTheDocument();
});

it("hides every amount, and remembers it", async () => {
  renderPage();
  const hide = await screen.findByRole("button", { name: "Hide amounts" });

  await userEvent.click(hide);

  expect(hide).toHaveAttribute("aria-pressed", "true");
  expect(screen.queryByLabelText("474.50 MAD")).not.toBeInTheDocument();
  expect(screen.getAllByLabelText("Amount hidden").length).toBeGreaterThan(3);
  expect(localStorage.getItem("securewallet.hideAmounts")).toBe("1");
});

it("opens a movement's details and closes them with Escape", async () => {
  renderPage();

  await userEvent.click(await screen.findByRole("button", { name: /To Sara B\./ }));

  const dialog = screen.getByRole("dialog", { name: "To Sara B." });
  expect(within(dialog).getByText("Dinner at Café Clock")).toBeInTheDocument();
  expect(within(dialog).getByText("AT-00000041")).toBeInTheDocument();
  expect(within(dialog).getByText("Sara B., account 0861")).toBeInTheDocument();
  await userEvent.keyboard("{Escape}");
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});

it("filters the activity by search and direction", async () => {
  renderPage();
  await screen.findByRole("button", { name: /To Sara B\./ });

  await userEvent.click(screen.getByRole("button", { name: "Money in" }));
  expect(screen.queryByRole("button", { name: /To Sara B\./ })).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: /Money added/ })).toBeInTheDocument();

  await userEvent.type(screen.getByRole("searchbox"), "pizza");
  expect(screen.getByText("Nothing matches these filters.")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Clear the filters" }));
  expect(screen.getByRole("button", { name: /To Sara B\./ })).toBeInTheDocument();
});

it("names your own accounts in the activity, and starts a transfer from this account", async () => {
  const own: HistoryItem = {
    entry_id: 3,
    transfer_id: 42,
    kind: "transfer_out",
    amount: -10_000,
    counterparty_wallet_id: 870,
    counterparty_name: "Ali A.",
    note: "Monthly saving",
    created_at: new Date(now - 60_000).toISOString(),
  };
  history.unshift(own);
  renderPage();

  expect(await screen.findByRole("button", { name: /To Trip to Japan/ })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Transfer" }));
  expect(go).toHaveBeenCalledWith({ page: "transfer", from: 860 });
  history.shift();
});
