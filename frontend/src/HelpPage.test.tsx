import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeAll, expect, it, vi } from "vitest";

import type { Api, Message, User } from "./api";
import { HelpPage } from "./HelpPage";
import { UiProvider } from "./ui";

const user: User = { id: 1, full_name: "Ali Alaoui", email: "ali@example.com", two_factor_enabled: false, is_admin: false, role: "user" };

beforeAll(() => {
  Element.prototype.scrollIntoView = vi.fn();
});

function renderPage(parts: object = {}) {
  const go = vi.fn();
  const api = { messages: vi.fn().mockResolvedValue([]), ...parts } as unknown as Api;
  render(
    <UiProvider>
      <HelpPage api={api} user={user} go={go} />
    </UiProvider>,
  );
  return { go, api };
}

it("answers a typed question and offers the right page", async () => {
  const { go } = renderPage();

  await userEvent.type(screen.getByLabelText("Your question"), "how do I deposit a cheque?{Enter}");

  expect(screen.getByText(/add a photo of each side/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Deposit a check" }));
  expect(go).toHaveBeenCalledWith({ page: "deposit" });
});

it("hands a question it can't answer to the bank, as a message draft", async () => {
  renderPage();

  await userEvent.type(screen.getByLabelText("Your question"), "Can I get a mortgage?{Enter}");
  await userEvent.click(screen.getByRole("button", { name: "Send it to the bank" }));

  expect(screen.getByRole("tab", { name: /Messages/ })).toHaveAttribute("aria-selected", "true");
  expect(screen.getByLabelText("Your message")).toHaveValue("Can I get a mortgage?");
});

it("sends a message and shows the bank's answers", async () => {
  const answer: Message = { id: 1, from_bank: true, body: "Hello, how can we help?", created_at: "2026-12-18T09:00:00Z" };
  const mine: Message = { id: 2, from_bank: false, body: "My card", created_at: "2026-12-18T09:05:00Z" };
  const sendMessage = vi.fn().mockResolvedValue(mine);
  renderPage({ messages: vi.fn().mockResolvedValue([answer]), sendMessage });

  await userEvent.click(screen.getByRole("tab", { name: /Messages/ }));
  expect(await screen.findByText("Hello, how can we help?")).toBeInTheDocument();
  await userEvent.type(screen.getByLabelText("Your message"), "My card");
  await userEvent.click(screen.getByRole("button", { name: "Send message" }));

  expect(sendMessage).toHaveBeenCalledWith("My card");
  expect(screen.getAllByText("My card").length).toBeGreaterThan(0);
});
