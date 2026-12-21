import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";

import { type Api, ApiError } from "./api";
import { LoginPage } from "./LoginPage";

const ali = { id: 1, email: "ali@example.com", two_factor_enabled: true, is_admin: false, role: "user" };

function fakeApi(overrides: Partial<Api>): Api {
  return { me: vi.fn().mockResolvedValue(ali), ...overrides } as unknown as Api;
}

async function enterPassword() {
  await userEvent.type(screen.getByLabelText("Email"), "ali@example.com");
  await userEvent.type(screen.getByLabelText("Password"), "a-long-password");
  await userEvent.click(screen.getByRole("button", { name: "Log in" }));
}

it("asks for a code when the account has 2FA, then logs in", async () => {
  const loginWithCode = vi.fn().mockResolvedValue(undefined);
  const api = fakeApi({
    login: vi.fn().mockResolvedValue({ two_factor_required: true, mfa_token: "mfa-1", expires_in: 300 }),
    loginWithCode,
  });
  const onLoggedIn = vi.fn();
  render(<LoginPage api={api} onLoggedIn={onLoggedIn} />);

  await enterPassword();
  expect(onLoggedIn).not.toHaveBeenCalled();
  await userEvent.type(screen.getByLabelText("Code"), "12a3456");
  await userEvent.click(screen.getByRole("button", { name: "Log in" }));

  expect(loginWithCode).toHaveBeenCalledWith("mfa-1", "123456"); // letters are dropped
  expect(onLoggedIn).toHaveBeenCalledWith(ali);
});

it("logs straight in without 2FA", async () => {
  const api = fakeApi({
    login: vi.fn().mockResolvedValue({ access_token: "a", refresh_token: "r", expires_in: 900 }),
  });
  const onLoggedIn = vi.fn();
  render(<LoginPage api={api} onLoggedIn={onLoggedIn} />);

  await enterPassword();

  expect(onLoggedIn).toHaveBeenCalledWith(ali);
  expect(screen.queryByLabelText("Code")).not.toBeInTheDocument();
});

it("explains a refused login without saying whether the account exists", async () => {
  const api = fakeApi({
    login: vi.fn().mockRejectedValue(new ApiError(401, "invalid_credentials", "Incorrect email or password")),
  });
  render(<LoginPage api={api} onLoggedIn={vi.fn()} />);

  await enterPassword();

  expect(screen.getByRole("alert")).toHaveTextContent("Wrong email or password");
});

it("shows and hides the password on request", async () => {
  render(<LoginPage api={fakeApi({})} onLoggedIn={vi.fn()} />);
  const field = screen.getByLabelText("Password");
  expect(field).toHaveAttribute("type", "password");

  await userEvent.click(screen.getByRole("button", { name: "Show password" }));
  expect(field).toHaveAttribute("type", "text");

  await userEvent.click(screen.getByRole("button", { name: "Hide password" }));
  expect(field).toHaveAttribute("type", "password");
});
