import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";

import { type Api, ApiError, type Wallet } from "./api";
import { SendMoney } from "./SendMoney";

const wallet: Wallet = { id: 860, currency: "MAD", status: "active", balance: 1_000_000 };
const sara = { wallet_id: 861, currency: "MAD", name: "Sara B." };

function setup(transfer: ReturnType<typeof vi.fn>, options: { twoFactorOn?: boolean; recipient?: unknown } = {}) {
  let n = 0;
  const recipient = vi.fn().mockResolvedValue(options.recipient ?? sara);
  const api = { transfer, recipient } as unknown as Api;
  const onSent = vi.fn();
  render(
    <SendMoney
      api={api}
      wallet={wallet}
      twoFactorOn={options.twoFactorOn ?? true}
      onSent={onSent}
      payees={[{ walletId: 861, name: "Sara B." }]}
      newKey={() => `key-${++n}`}
    />,
  );
  return { onSent, recipient };
}

async function fill(to: string, amount: string, note = "") {
  await userEvent.type(screen.getByLabelText("To wallet"), to);
  await userEvent.type(screen.getByLabelText("Amount in MAD"), amount);
  if (note) await userEvent.type(screen.getByLabelText(/Note/), note);
}

const next = () => userEvent.click(screen.getByRole("button", { name: "Continue" }));
const confirm = () => userEvent.click(screen.getByRole("button", { name: /^Send [\d,.]+ MAD$/ }));

it("checks who the wallet belongs to, then sends the amount in centimes with the note", async () => {
  const transfer = vi.fn().mockResolvedValue({ id: 1 });
  const { onSent, recipient } = setup(transfer);

  await fill("861", "125.50", "Dinner");
  await next();

  expect(recipient).toHaveBeenCalledWith(861);
  expect(screen.getByRole("heading", { name: "Check and confirm" })).toBeInTheDocument();
  expect(screen.getByText("Sara B.")).toBeInTheDocument();
  expect(transfer).not.toHaveBeenCalled(); // nothing moves before the confirmation

  await confirm();

  expect(transfer).toHaveBeenCalledWith(860, 861, 12_550, expect.any(String), undefined, "Dinner");
  expect(screen.getByRole("heading", { name: "Money sent" })).toBeInTheDocument();
  expect(screen.getByText(/MAD to Sara B\./)).toHaveTextContent("125.50 MAD to Sara B.");
  expect(onSent).toHaveBeenCalled();
});

it("warns when the wallet's owner has no name to check", async () => {
  setup(vi.fn(), { recipient: { ...sara, name: null } });

  await fill("861", "40");
  await next();

  expect(screen.getByText(/hasn't added a name/)).toBeInTheDocument();
});

it("stops at the first step when no wallet has the number", async () => {
  const transfer = vi.fn();
  const { recipient } = setup(transfer);
  recipient.mockRejectedValue(new ApiError(404, "recipient_not_found", "No wallet has this number"));

  await fill("999", "40");
  await next();

  expect(screen.getByRole("alert")).toHaveTextContent("There's no wallet with that number.");
  expect(transfer).not.toHaveBeenCalled();
});

it("fills the wallet number from a recent payee", async () => {
  setup(vi.fn());

  await userEvent.click(screen.getByRole("button", { name: "Sara B." }));

  expect(screen.getByLabelText("To wallet")).toHaveValue("861");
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
  await userEvent.click(screen.getByRole("button", { name: "Send another payment" }));
  await fill("861", "40");
  await next();
  await confirm();

  const keys = transfer.mock.calls.map((call) => call[3]);
  expect(keys[0]).not.toBe(keys[1]);
});

it("asks for a 2FA code from 5,000.00 MAD", async () => {
  const transfer = vi.fn().mockResolvedValue({ id: 1 });
  setup(transfer);

  await fill("861", "5000");
  await next();
  await userEvent.type(screen.getByLabelText(/2FA code/), "654321");
  await confirm();

  expect(transfer).toHaveBeenCalledWith(860, 861, 500_000, expect.any(String), "654321", "");
});

it("blocks a large payment for users without 2FA and says how to turn it on", async () => {
  setup(vi.fn(), { twoFactorOn: false });

  await fill("861", "6000");
  await next();

  expect(screen.getByText(/needs two-factor login/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Send 6,000.00 MAD" })).toBeDisabled();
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
