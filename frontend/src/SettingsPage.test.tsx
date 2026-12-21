import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";

import { type Api, ApiError, type User } from "./api";
import { SettingsPage } from "./SettingsPage";

const off: User = { id: 1, full_name: null, email: "ali@example.com", two_factor_enabled: false, is_admin: false, role: "user" };
const on: User = { ...off, two_factor_enabled: true };
const admin: User = { ...off, is_admin: true, role: "admin" };

/** An Api with only the given methods, plus an empty activity list for the sign-ins section. */
function fake(parts: object): Api {
  return { activity: vi.fn().mockResolvedValue([]), ...parts } as unknown as Api;
}

const setup = {
  secret: "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP",
  otpauth_uri: "otpauth://totp/Atlas:ali@example.com?secret=JBSWY3DPEHPK3PXP",
  qr_code_svg: '<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>',
};

it("shows the QR code and key, then turns 2FA on with a first code", async () => {
  const enableTwoFactor = vi.fn().mockResolvedValue(undefined);
  const api = fake({
    startTwoFactor: vi.fn().mockResolvedValue(setup),
    enableTwoFactor,
    me: vi.fn().mockResolvedValue(on),
  });
  const onChanged = vi.fn();
  render(<SettingsPage api={api} user={admin} onChanged={onChanged} onPasswordChanged={vi.fn()} />);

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
  const api = fake({
    startTwoFactor: vi.fn().mockResolvedValue(setup),
    enableTwoFactor: vi.fn().mockRejectedValue(new ApiError(401, "invalid_two_factor_code", "Invalid code")),
  });
  const onChanged = vi.fn();
  render(<SettingsPage api={api} user={admin} onChanged={onChanged} onPasswordChanged={vi.fn()} />);

  await userEvent.click(screen.getByRole("button", { name: "Set up two-factor login" }));
  await userEvent.type(screen.getByLabelText("Code"), "000000");
  await userEvent.click(screen.getByRole("button", { name: "Turn on two-factor login" }));

  expect(screen.getByRole("alert")).toHaveTextContent("That code didn't work");
  expect(screen.getByLabelText("Code")).toHaveValue("");
  expect(onChanged).not.toHaveBeenCalled();
});

it("turns 2FA off with the password and a code", async () => {
  const disableTwoFactor = vi.fn().mockResolvedValue(undefined);
  const api = fake({ disableTwoFactor, me: vi.fn().mockResolvedValue(off) });
  const onChanged = vi.fn();
  render(<SettingsPage api={api} user={on} onChanged={onChanged} onPasswordChanged={vi.fn()} />);

  expect(screen.getByText("On")).toBeInTheDocument();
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
    <SettingsPage
      api={fake({ changePassword })}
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
    <SettingsPage api={fake({ changePassword })} user={off} onChanged={vi.fn()} onPasswordChanged={vi.fn()} />,
  );

  await userEvent.click(screen.getByRole("button", { name: "Change password" }));
  await userEvent.type(screen.getByLabelText("New password"), "three quiet camels");
  await userEvent.type(screen.getByLabelText("Repeat new password"), "three quiet camel");
  await userEvent.click(screen.getByRole("button", { name: "Change password" }));

  expect(screen.getByRole("alert")).toHaveTextContent("don't match");
  expect(changePassword).not.toHaveBeenCalled();
});

it("saves a name and shows the short form others will see", async () => {
  const named = { ...off, full_name: "Ali Alaoui" };
  const updateName = vi.fn().mockResolvedValue(named);
  const onChanged = vi.fn();
  render(<SettingsPage api={fake({ updateName })} user={off} onChanged={onChanged} onPasswordChanged={vi.fn()} />);

  await userEvent.click(screen.getByRole("button", { name: "Add name" }));
  await userEvent.type(screen.getByLabelText("Full name"), "Ali Alaoui");

  expect(screen.getByText("Others will see: Ali A.")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Save name" }));
  expect(updateName).toHaveBeenCalledWith("Ali Alaoui");
  expect(onChanged).toHaveBeenCalledWith(named);
});

it("lists recent sign-ins and flags failed ones", async () => {
  const activity = vi.fn().mockResolvedValue([
    {
      action: "login.failed",
      created_at: "2026-12-18T09:00:00Z",
      ip: "203.0.113.9",
      user_agent: "Mozilla/5.0 (X11; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0",
    },
    {
      action: "login.succeeded",
      created_at: "2026-12-17T20:00:00Z",
      ip: "198.51.100.4",
      user_agent: "Mozilla/5.0 (Windows NT 10.0) AppleWebKit/537.36 Chrome/131.0 Safari/537.36",
    },
  ]);
  render(<SettingsPage api={fake({ activity })} user={off} onChanged={vi.fn()} onPasswordChanged={vi.fn()} />);

  const failed = (await screen.findByText("Failed sign-in")).closest("li");
  expect(failed).toHaveClass("alarm");
  expect(failed).toHaveTextContent("Firefox on Linux, 203.0.113.9");
  expect(screen.getByText("Signed in").closest("li")).toHaveTextContent("Chrome on Windows");
});

it("shows customers their email, name and password, without two-factor login", () => {
  render(<SettingsPage api={fake({})} user={off} onChanged={vi.fn()} onPasswordChanged={vi.fn()} />);

  expect(screen.getByRole("heading", { level: 1, name: "Settings" })).toBeInTheDocument();
  expect(screen.getByRole("region", { name: "Profile" })).toHaveTextContent("ali@example.com");
  expect(screen.getByRole("region", { name: "Logging in" })).toHaveTextContent("Password");
  expect(screen.queryByText("Two-factor login")).not.toBeInTheDocument();
});

it("still offers two-factor login to admins, who need it for the Bank admin pages", () => {
  render(<SettingsPage api={fake({})} user={admin} onChanged={vi.fn()} onPasswordChanged={vi.fn()} />);

  expect(screen.getByRole("region", { name: "Logging in" })).toHaveTextContent("Two-factor login");
});
