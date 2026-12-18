import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";

import { type Api, ApiError, type User } from "./api";
import { SecurityPage } from "./SecurityPage";

const off: User = { id: 1, email: "ali@example.com", two_factor_enabled: false, is_admin: false };
const on: User = { ...off, two_factor_enabled: true };

const setup = {
  secret: "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP",
  otpauth_uri: "otpauth://totp/SecureWallet:ali@example.com?secret=JBSWY3DPEHPK3PXP",
  qr_code_svg: '<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>',
};

it("shows the QR code and key, then turns 2FA on with a first code", async () => {
  const enableTwoFactor = vi.fn().mockResolvedValue(undefined);
  const api = {
    startTwoFactor: vi.fn().mockResolvedValue(setup),
    enableTwoFactor,
    me: vi.fn().mockResolvedValue(on),
  } as unknown as Api;
  const onChanged = vi.fn();
  render(<SecurityPage api={api} user={off} onChanged={onChanged} onPasswordChanged={vi.fn()} />);

  await userEvent.click(screen.getByRole("button", { name: "Set up two-factor login" }));

  const qr = screen.getByRole("img", { name: /QR code/ });
  // The SVG goes in as an image source, where its <script> can't run, never as page markup.
  expect(qr.getAttribute("src")).toMatch(/^data:image\/svg\+xml/);
  expect(document.querySelector("script")).toBeNull();
  expect(screen.getByText("JBSW Y3DP EHPK 3PXP JBSW Y3DP EHPK 3PXP")).toBeInTheDocument();

  await userEvent.type(screen.getByLabelText("Code"), "123456");
  await userEvent.click(screen.getByRole("button", { name: "Turn on two-factor login" }));

  expect(enableTwoFactor).toHaveBeenCalledWith("123456");
  expect(onChanged).toHaveBeenCalledWith(on);
});

it("keeps 2FA off and explains when the first code is wrong", async () => {
  const api = {
    startTwoFactor: vi.fn().mockResolvedValue(setup),
    enableTwoFactor: vi.fn().mockRejectedValue(new ApiError(401, "invalid_two_factor_code", "Invalid code")),
  } as unknown as Api;
  const onChanged = vi.fn();
  render(<SecurityPage api={api} user={off} onChanged={onChanged} onPasswordChanged={vi.fn()} />);

  await userEvent.click(screen.getByRole("button", { name: "Set up two-factor login" }));
  await userEvent.type(screen.getByLabelText("Code"), "000000");
  await userEvent.click(screen.getByRole("button", { name: "Turn on two-factor login" }));

  expect(screen.getByRole("alert")).toHaveTextContent("That code didn't work");
  expect(screen.getByLabelText("Code")).toHaveValue("");
  expect(onChanged).not.toHaveBeenCalled();
});

it("turns 2FA off with the password and a code", async () => {
  const disableTwoFactor = vi.fn().mockResolvedValue(undefined);
  const api = { disableTwoFactor, me: vi.fn().mockResolvedValue(off) } as unknown as Api;
  const onChanged = vi.fn();
  render(<SecurityPage api={api} user={on} onChanged={onChanged} onPasswordChanged={vi.fn()} />);

  expect(screen.getByRole("heading", { name: "Your account is well protected" })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Manage two-factor login" }));
  await userEvent.type(screen.getByLabelText("Password"), "a-long-password");
  await userEvent.type(screen.getByLabelText("Code"), "654321");
  await userEvent.click(screen.getByRole("button", { name: "Turn off two-factor login" }));

  expect(disableTwoFactor).toHaveBeenCalledWith("a-long-password", "654321");
  expect(onChanged).toHaveBeenCalledWith(off);
});

it("changes the password, then sends the user back to log in", async () => {
  const changePassword = vi.fn().mockResolvedValue(undefined);
  const onPasswordChanged = vi.fn();
  render(
    <SecurityPage
      api={{ changePassword } as unknown as Api}
      user={off}
      onChanged={vi.fn()}
      onPasswordChanged={onPasswordChanged}
    />,
  );

  await userEvent.click(screen.getByRole("button", { name: "Change password" }));
  await userEvent.type(screen.getByLabelText("Current password"), "old-long-password");
  await userEvent.type(screen.getByLabelText("New password"), "three quiet camels");
  await userEvent.type(screen.getByLabelText("Repeat new password"), "three quiet camels");
  await userEvent.click(screen.getByRole("button", { name: "Change password" }));

  expect(changePassword).toHaveBeenCalledWith("old-long-password", "three quiet camels", undefined);
  expect(onPasswordChanged).toHaveBeenCalled();
});

it("catches a mistyped new password before asking the server", async () => {
  const changePassword = vi.fn();
  render(
    <SecurityPage api={{ changePassword } as unknown as Api} user={off} onChanged={vi.fn()} onPasswordChanged={vi.fn()} />,
  );

  await userEvent.click(screen.getByRole("button", { name: "Change password" }));
  await userEvent.type(screen.getByLabelText("New password"), "three quiet camels");
  await userEvent.type(screen.getByLabelText("Repeat new password"), "three quiet camel");
  await userEvent.click(screen.getByRole("button", { name: "Change password" }));

  expect(screen.getByRole("alert")).toHaveTextContent("don't match");
  expect(changePassword).not.toHaveBeenCalled();
});
