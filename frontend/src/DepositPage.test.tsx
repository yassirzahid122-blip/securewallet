import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeAll, expect, it, vi } from "vitest";

import { type Api, ApiError, type Check, type Wallet } from "./api";
import { DepositPage } from "./DepositPage";
import { UiProvider } from "./ui";

const account: Wallet = {
  id: 2,
  currency: "MAD",
  account_type: "checking",
  nickname: "Everyday",
  status: "active",
  created_at: "2026-01-01T00:00:00Z",
  balance: 0,
  daily_limit: 2_000_000,
  sent_today: 0,
  goal_amount: null,
  goal_on: null,
};
const rejected: Check = {
  id: 4,
  wallet_id: 2,
  amount: 50_000,
  status: "rejected",
  rejection_reason: "The photo is blurry",
  created_at: "2026-12-01T10:00:00Z",
  reviewed_at: "2026-12-02T10:00:00Z",
};

beforeAll(() => {
  // jsdom has no blob: URLs.
  URL.createObjectURL = vi.fn(() => "blob:preview");
  URL.revokeObjectURL = vi.fn();
});

const photo = (name: string, type = "image/jpeg", size = 1000) => new File([new Uint8Array(size)], name, { type });

function renderPage(parts: object = {}) {
  const api = {
    wallets: vi.fn().mockResolvedValue([account]),
    checks: vi.fn().mockResolvedValue([rejected]),
    ...parts,
  } as unknown as Api;
  render(
    <UiProvider>
      <DepositPage api={api} />
    </UiProvider>,
  );
  return api;
}

it("sends the amount in centimes with both photos", async () => {
  const deposited: Check = { ...rejected, id: 5, amount: 125_050, status: "pending", rejection_reason: null };
  const depositCheck = vi.fn().mockResolvedValue(deposited);
  renderPage({ depositCheck });
  const front = photo("front.jpg");
  const back = photo("back.jpg");

  await userEvent.type(await screen.findByLabelText("Amount on the check, in MAD"), "1250.50");
  await userEvent.upload(screen.getByLabelText(/Front of the check/), front);
  await userEvent.upload(screen.getByLabelText(/Back of the check/), back);
  await userEvent.click(screen.getByRole("button", { name: "Deposit check" }));

  expect(depositCheck).toHaveBeenCalledWith(2, 125_050, front, back);
  expect(screen.getByRole("heading", { name: "Check received" })).toBeInTheDocument();
});

it("needs both photos before anything is sent", async () => {
  const depositCheck = vi.fn();
  renderPage({ depositCheck });

  await userEvent.type(await screen.findByLabelText("Amount on the check, in MAD"), "100");
  await userEvent.upload(screen.getByLabelText(/Front of the check/), photo("front.jpg"));
  await userEvent.click(screen.getByRole("button", { name: "Deposit check" }));

  expect(screen.getByRole("alert")).toHaveTextContent("front and of the back");
  expect(depositCheck).not.toHaveBeenCalled();
});

it("refuses a photo that is too big, before uploading it", async () => {
  renderPage();

  await userEvent.upload(
    await screen.findByLabelText(/Front of the check/),
    photo("huge.jpg", "image/jpeg", 5 * 1024 * 1024 + 1),
  );

  expect(screen.getByRole("alert")).toHaveTextContent("5 MB or less");
});

it("explains a check that was already deposited", async () => {
  const depositCheck = vi.fn().mockRejectedValue(new ApiError(409, "duplicate_check", "Already deposited"));
  renderPage({ depositCheck });

  await userEvent.type(await screen.findByLabelText("Amount on the check, in MAD"), "100");
  await userEvent.upload(screen.getByLabelText(/Front of the check/), photo("front.jpg"));
  await userEvent.upload(screen.getByLabelText(/Back of the check/), photo("back.jpg"));
  await userEvent.click(screen.getByRole("button", { name: "Deposit check" }));

  expect(screen.getByRole("alert")).toHaveTextContent("already deposited");
});

it("lists checks with their status and why one was rejected", async () => {
  renderPage();

  expect(await screen.findByText("Rejected")).toBeInTheDocument();
  expect(screen.getByText("Reason: The photo is blurry")).toBeInTheDocument();
});
