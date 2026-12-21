import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";

import { type Api, ApiError, type Wallet } from "./api";
import { SendMoney } from "./SendMoney";

const base = {
  currency: "MAD",
  status: "active",
  created_at: "2026-01-01T00:00:00Z",
  daily_limit: 2_000_000,
  sent_today: 0,
  goal_amount: null,
  goal_on: null,
};
const wallet: Wallet = { ...base, id: 860, account_type: "checking", nickname: "Everyday", balance: 1_000_000 };
const savings: Wallet = { ...base, id: 870, account_type: "savings", nickname: "Trip to Japan", balance: 20_000 };
const sara = { wallet_id: 861, currency: "MAD", name: "Sara B." };

function setup(transfer: ReturnType<typeof vi.fn>, options: { recipient?: unknown } = {}) {
  let n = 0;
  const recipient = vi.fn().mockResolvedValue(options.recipient ?? sara);
  const api = { transfer, recipient } as unknown as Api;
  const onSent = vi.fn();
  render(
    <SendMoney
      api={api}
      accounts={[wallet, savings]}
      onSent={onSent}
      payees={[{ walletId: 861, name: "Sara B." }]}
      newKey={() => `key-${++n}`}
    />,
  );
  return { onSent, recipient };
}

async function fill(to: string, amount: string, note = "") {
  await userEvent.type(screen.getByLabelText("To account number"), to);
  await userEvent.type(screen.getByLabelText("Amount in MAD"), amount);
  if (note) await userEvent.type(screen.getByLabelText(/Note/), note);
}

const next = () => userEvent.click(screen.getByRole("button", { name: "Continue" }));
const confirm = () => userEvent.click(screen.getByRole("button", { name: /^Send [\d,.]+ MAD$/ }));

it("checks who the account belongs to, then sends the amount in centimes with the note", async () => {
  const transfer = vi.fn().mockResolvedValue({ id: 1 });
  const { onSent, recipient } = setup(transfer);

  await fill("861", "125.50", "Dinner");
  await next();

  expect(recipient).toHaveBeenCalledWith(861);
  expect(screen.getByRole("heading", { name: "Check and confirm" })).toBeInTheDocument();
  expect(screen.getByText("Sara B.")).toBeInTheDocument();
  expect(transfer).not.toHaveBeenCalled(); // nothing moves before the confirmation

  await confirm();

  expect(transfer).toHaveBeenCalledWith(860, 861, 12_550, expect.any(String), "Dinner");
  expect(screen.getByRole("heading", { name: "Money sent" })).toBeInTheDocument();
  expect(screen.getByText(/MAD to Sara B\./)).toHaveTextContent("125.50 MAD to Sara B.");
  expect(onSent).toHaveBeenCalled();
});

it("warns when the account's owner has no name to check", async () => {
  setup(vi.fn(), { recipient: { ...sara, name: null } });

  await fill("861", "40");
  await next();

  expect(screen.getByText(/hasn't added a name/)).toBeInTheDocument();
});

it("stops at the first step when no account has the number", async () => {
  const transfer = vi.fn();
  const { recipient } = setup(transfer);
  recipient.mockRejectedValue(new ApiError(404, "recipient_not_found", "No account has this number"));

  await fill("999", "40");
  await next();

  expect(screen.getByRole("alert")).toHaveTextContent("There's no account with that number.");
  expect(transfer).not.toHaveBeenCalled();
});

it("fills the account number from a recent payee", async () => {
  setup(vi.fn());

  await userEvent.click(screen.getByRole("button", { name: "Sara B." }));

  expect(screen.getByLabelText("To account number")).toHaveValue("861");
});

it("reuses the same key when Send is pressed again after a network error", async () => {
  const transfer = vi.fn().mockRejectedValueOnce(new TypeError("Failed to fetch")).mockResolvedValueOnce({ id: 1 });
  setup(transfer);

  await fill("861", "40");
  await next();
  await confirm();
  expect(screen.getByRole("alert")).toHaveTextContent("it won't pay twice");
  await confirm();

  const keys = transfer.mock.calls.map((call) => call[3]);
  expect(keys[0]).toBe(keys[1]);
});

it("uses a new key for the next payment", async () => {
  const transfer = vi.fn().mockResolvedValue({ id: 1 });
  setup(transfer);

  await fill("861", "40");
  await next();
  await confirm();
  await userEvent.click(screen.getByRole("button", { name: "Make another transfer" }));
  await fill("861", "40");
  await next();
  await confirm();

  const keys = transfer.mock.calls.map((call) => call[3]);
  expect(keys[0]).not.toBe(keys[1]);
});

it("sends a large payment without asking for a 2FA code", async () => {
  const transfer = vi.fn().mockResolvedValue({ id: 1 });
  setup(transfer);

  await fill("861", "6000");
  await next();

  expect(screen.queryByLabelText(/2FA code/)).not.toBeInTheDocument();
  await confirm();
  expect(transfer).toHaveBeenCalledWith(860, 861, 600_000, expect.any(String), "");
});

it("refuses a malformed amount, or more than the balance, without calling the API", async () => {
  const transfer = vi.fn();
  const { recipient } = setup(transfer);

  await fill("861", "12.345");
  await next();
  expect(screen.getByRole("alert")).toHaveTextContent("Enter an amount like 125 or 125.50");

  await userEvent.clear(screen.getByLabelText("Amount in MAD"));
  await userEvent.type(screen.getByLabelText("Amount in MAD"), "10000.01");
  await next();
  expect(screen.getByRole("alert")).toHaveTextContent("Not enough money");

  expect(recipient).not.toHaveBeenCalled();
  expect(transfer).not.toHaveBeenCalled();
});

it("moves money to one of your own accounts without a name check", async () => {
  const transfer = vi.fn().mockResolvedValue({ id: 1 });
  const { recipient } = setup(transfer);

  await userEvent.click(screen.getByRole("button", { name: "My accounts" }));
  expect(screen.getByLabelText("To")).toHaveDisplayValue(/Trip to Japan/);
  await userEvent.type(screen.getByLabelText("Amount in MAD"), "250");
  await next();

  expect(recipient).not.toHaveBeenCalled();
  expect(screen.getByText("You're moving")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Move 250.00 MAD" }));

  expect(transfer).toHaveBeenCalledWith(860, 870, 25_000, expect.any(String), "");
  expect(screen.getByRole("heading", { name: "Money moved" })).toBeInTheDocument();
});

it("sends from the account the person picks", async () => {
  const transfer = vi.fn();
  setup(transfer);

  await userEvent.selectOptions(screen.getByLabelText("From"), "870");
  await fill("861", "300");
  await next();

  // The savings account holds 200.00 MAD.
  expect(screen.getByRole("alert")).toHaveTextContent("Not enough money in Trip to Japan");
});

it("points to My accounts when someone types their own account number", async () => {
  setup(vi.fn());

  await fill("870", "10");
  await next();

  expect(screen.getByRole("alert")).toHaveTextContent("one of your own accounts");
});
