import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";

import { type Api, ApiError, type Card, type Wallet } from "./api";
import { CardsPage } from "./CardsPage";

const base = {
  currency: "MAD",
  status: "active",
  created_at: "2026-01-01T00:00:00Z",
  daily_limit: 2_000_000,
  sent_today: 0,
  goal_amount: null,
  goal_on: null,
  balance: 100_000,
};
const everyday: Wallet = { ...base, id: 2, account_type: "checking", nickname: "Everyday" };
const bills: Wallet = { ...base, id: 3, account_type: "checking", nickname: "Bills" };
const savings: Wallet = { ...base, id: 7, account_type: "savings", nickname: "Trip" };
const card: Card = { id: 5, wallet_id: 2, last4: "4821", expires_on: "2029-12-31", status: "active", payment_limit: null };

function setup(extra: Record<string, unknown> = {}, cards: Card[] = [card]) {
  const api = {
    wallets: vi.fn().mockResolvedValue([everyday, bills, savings]),
    cards: vi.fn().mockResolvedValue(cards),
    ...extra,
  } as unknown as Api;
  render(<CardsPage api={api} holder="Ali Alaoui" newKey={() => "key-1"} />);
  return api;
}

it("shows a card per checking account, and offers one where there is none", async () => {
  const issueCard = vi.fn().mockResolvedValue({ ...card, id: 6, wallet_id: 3, last4: "0042" });
  setup({ issueCard });

  expect(await screen.findByText("Card ending 4821")).toBeInTheDocument();
  expect(screen.getByText("12/29")).toBeInTheDocument();
  expect(screen.queryByText("Trip")).not.toBeInTheDocument(); // savings accounts get no card
  await userEvent.click(screen.getByRole("button", { name: "Get a virtual card" }));
  expect(issueCard).toHaveBeenCalledWith(3);
});

it("freezes and unfreezes with one switch", async () => {
  const freezeCard = vi.fn().mockResolvedValue({ ...card, status: "frozen" });
  setup({ freezeCard }, [{ ...card, status: "frozen" }]);

  const toggle = await screen.findByRole("switch", { name: "Freeze card ending 4821" });
  expect(toggle).toHaveAttribute("aria-checked", "true");
  expect(screen.getByText("Frozen")).toBeInTheDocument();
  await userEvent.click(toggle);
  expect(freezeCard).toHaveBeenCalledWith(5, false);
});

it("sets a per-payment limit and shows a refused card payment", async () => {
  const setCardLimit = vi.fn().mockResolvedValue({ ...card, payment_limit: 20_000 });
  const payWithCard = vi
    .fn()
    .mockRejectedValue(new ApiError(409, "card_limit_exceeded", "This card pays up to 200.00 MAD at a time"));
  setup({ setCardLimit, payWithCard });

  await userEvent.type(await screen.findByLabelText("Most per payment, in MAD"), "200");
  await userEvent.click(screen.getByRole("button", { name: "Save limit" }));
  expect(setCardLimit).toHaveBeenCalledWith(5, 20_000);

  await userEvent.click(screen.getByText("Try a card payment"));
  await userEvent.type(screen.getAllByLabelText("Amount in MAD")[0] as HTMLElement, "250");
  await userEvent.click(screen.getByRole("button", { name: "Pay" }));
  expect(payWithCard).toHaveBeenCalledWith(5, "Marjane", 25_000, "key-1");
  expect(await screen.findByRole("alert")).toHaveTextContent("up to 200.00 MAD");
});
