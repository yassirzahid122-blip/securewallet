import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";

import { AdminPage } from "./AdminPage";
import { type Alert, type Api, ApiError } from "./api";
import { UiProvider } from "./ui";

const alert: Alert = {
  id: 7,
  created_at: "2026-12-18T10:00:00Z",
  rule: "velocity",
  user_id: 3,
  user_email: "ali@example.com",
  wallet_id: 860,
  transfer_id: 8357,
  details: { transfers_last_minute: 6, limit: 5 },
  reviewed_at: null,
  resolution: null,
};

it("explains each alert and sends the admin's decision", async () => {
  const reviewAlert = vi.fn().mockResolvedValue({});
  const api = {
    alerts: vi.fn().mockResolvedValueOnce([alert]).mockResolvedValue([]),
    reviewAlert,
  } as unknown as Api;
  render(<AdminPage api={api} />);

  expect(await screen.findByText("6 transfers in a minute (limit 5)")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Confirm and freeze" }));

  expect(reviewAlert).toHaveBeenCalledWith(7, "confirmed", true);
  expect(await screen.findByText("Nothing to review.")).toBeInTheDocument();
});

it("tells an admin with a password-only login to use 2FA", async () => {
  const api = {
    alerts: vi.fn().mockRejectedValue(new ApiError(403, "two_factor_login_required", "")),
  } as unknown as Api;
  render(<AdminPage api={api} />);

  expect(await screen.findByRole("alert")).toHaveTextContent("Admin pages need a two-factor login");
});

it("approves a check after showing both photos", async () => {
  URL.createObjectURL = vi.fn(() => "blob:photo");
  URL.revokeObjectURL = vi.fn();
  const check = {
    id: 3,
    wallet_id: 2,
    amount: 125_000,
    status: "pending",
    rejection_reason: null,
    created_at: "2026-12-18T10:00:00Z",
    reviewed_at: null,
    user_id: 1,
    user_email: "ali@example.com",
  };
  const approveCheck = vi.fn().mockResolvedValue({ ...check, status: "approved" });
  const adminChecks = vi.fn().mockResolvedValueOnce([check]).mockResolvedValue([]);
  const api = {
    alerts: vi.fn().mockResolvedValue([]),
    adminChecks,
    adminCheckPhoto: vi.fn().mockResolvedValue(new Blob(["x"], { type: "image/jpeg" })),
    approveCheck,
  } as unknown as Api;
  render(
    <UiProvider>
      <AdminPage api={api} />
    </UiProvider>,
  );

  await userEvent.click(screen.getByRole("tab", { name: "Check deposits" }));
  expect(await screen.findByRole("img", { name: "Front of the check" })).toBeInTheDocument();
  expect(screen.getByRole("img", { name: "Back of the check" })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Approve and credit" }));

  expect(approveCheck).toHaveBeenCalledWith(3);
  expect(await screen.findByText("No checks waiting.")).toBeInTheDocument();
});

it("shows support staff only the customers' messages", async () => {
  const alerts = vi.fn();
  const api = { alerts, conversations: vi.fn().mockResolvedValue([]) } as unknown as Api;
  render(
    <UiProvider>
      <AdminPage api={api} supportOnly />
    </UiProvider>,
  );

  expect(screen.getByRole("heading", { name: "Bank support" })).toBeInTheDocument();
  expect(screen.getAllByRole("tab").map((tab) => tab.textContent)).toEqual(["Messages"]);
  expect(screen.getByRole("tab", { name: "Messages" })).toHaveAttribute("aria-selected", "true");
  expect(alerts).not.toHaveBeenCalled();
});
