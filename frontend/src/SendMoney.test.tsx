import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";

import type { Api, Wallet } from "./api";
import { SendMoney } from "./SendMoney";

const wallet: Wallet = { id: 860, currency: "MAD", status: "active", balance: 1_000_000 };

function setup(transfer: ReturnType<typeof vi.fn>, twoFactorOn = true) {
  let n = 0;
  const api = { transfer } as unknown as Api;
  const onSent = vi.fn();
  render(<SendMoney api={api} wallet={wallet} twoFactorOn={twoFactorOn} onSent={onSent} newKey={() => `key-${++n}`} />);
  return { onSent };
}

async function fill(to: string, amount: string) {
  await userEvent.type(screen.getByLabelText("To wallet"), to);
  await userEvent.type(screen.getByLabelText("Amount in MAD"), amount);
}

const send = () => userEvent.click(screen.getByRole("button", { name: "Send" }));

it("sends the amount in centimes", async () => {
  const transfer = vi.fn().mockResolvedValue({ id: 1 });
  const { onSent } = setup(transfer);

  await fill("861", "125.50");
  await send();

  expect(transfer).toHaveBeenCalledWith(860, 861, 12_550, expect.any(String), undefined);
  expect(screen.getByRole("status")).toHaveTextContent("Sent 125.50 MAD to wallet 861.");
  expect(onSent).toHaveBeenCalled();
});

it("reuses the same key when Send is pressed again after a network error", async () => {
  const transfer = vi
    .fn()
    .mockRejectedValueOnce(new TypeError("Failed to fetch"))
    .mockResolvedValueOnce({ id: 1 });
  setup(transfer);

  await fill("861", "40");
  await send();
  expect(screen.getByRole("alert")).toHaveTextContent("it won't pay twice");
  await send();

  const keys = transfer.mock.calls.map((call) => call[3]);
  expect(keys[0]).toBe(keys[1]);
});

it("uses a new key for the next payment", async () => {
  const transfer = vi.fn().mockResolvedValue({ id: 1 });
  setup(transfer);

  await fill("861", "40");
  await send();
  await fill("861", "40");
  await send();

  const keys = transfer.mock.calls.map((call) => call[3]);
  expect(keys[0]).not.toBe(keys[1]);
});

it("asks for a 2FA code from 5,000.00 MAD", async () => {
  const transfer = vi.fn().mockResolvedValue({ id: 1 });
  setup(transfer);

  await fill("861", "4999.99");
  expect(screen.queryByLabelText(/2FA code/)).not.toBeInTheDocument();
  await userEvent.type(screen.getByLabelText("Amount in MAD"), "{backspace}{backspace}{backspace}{backspace}{backspace}{backspace}{backspace}5000");
  await userEvent.type(screen.getByLabelText(/2FA code/), "654321");
  await send();

  expect(transfer).toHaveBeenCalledWith(860, 861, 500_000, expect.any(String), "654321");
});

it("tells users without 2FA how to turn it on", async () => {
  setup(vi.fn(), false);

  await fill("861", "6000");

  expect(screen.getByText(/needs two-factor login/)).toBeInTheDocument();
});

it("refuses a malformed amount without calling the API", async () => {
  const transfer = vi.fn();
  setup(transfer);

  await fill("861", "12.345");
  await send();

  expect(screen.getByRole("alert")).toHaveTextContent("Enter an amount like 125 or 125.50");
  expect(transfer).not.toHaveBeenCalled();
});
