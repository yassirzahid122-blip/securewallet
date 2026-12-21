// The whole story in a real browser: a customer logs in, a reload keeps the session,
// they send money and deposit a check, an admin approves it, and the customer's open
// page hears about it within 2 seconds without a reload.

import { readFileSync } from "node:fs";

import { type Page, expect, test } from "@playwright/test";

import { ADMIN_SECRET_FILE } from "./global-setup";
import { ADMIN, ADMIN_PASSWORD, ALI, PASSWORD, SARA, api, checkPhoto, login, totp } from "./helpers";

async function logIn(page: Page, email: string, password: string) {
  await page.goto("/");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Log in" }).click();
}

test("send money, deposit a check, and see the bank approve it live", async ({ browser }) => {
  const sarasWallet = (await api<{ id: number }[]>(await login(SARA), "GET", "/wallets"))[0]!.id;

  // Ali logs in, and a reload keeps him logged in (refresh token in an HttpOnly cookie).
  const ali = await (await browser.newContext()).newPage();
  await logIn(ali, ALI, PASSWORD);
  await expect(ali.getByRole("button", { name: "Log out" })).toBeVisible();
  await ali.reload();
  await expect(ali.getByRole("button", { name: "Log out" })).toBeVisible();
  expect(await ali.evaluate(() => document.cookie)).not.toContain("sw_refresh"); // scripts can't read it

  // He sends Sara 120 MAD.
  await ali.getByRole("button", { name: "Transfer" }).first().click();
  await ali.getByLabel("To account number").fill(String(sarasWallet));
  await ali.getByLabel("Amount in MAD").fill("120");
  await ali.getByRole("button", { name: "Continue" }).click();
  await ali.getByRole("button", { name: /^Send 120\.00/ }).click();
  await expect(ali.getByRole("heading", { name: "Money sent" })).toBeVisible();

  // He deposits a check with two photos.
  await ali.getByRole("button", { name: "Deposit" }).first().click();
  await ali.getByLabel("Amount on the check, in MAD").fill("350");
  const files = ali.locator('input[type="file"]');
  await files.nth(0).setInputFiles({ name: "front.png", mimeType: "image/png", buffer: checkPhoto() });
  await files.nth(1).setInputFiles({ name: "back.png", mimeType: "image/png", buffer: checkPhoto() });
  await ali.getByRole("button", { name: "Deposit check" }).click();
  await expect(ali.getByRole("heading", { name: "Check received" })).toBeVisible();
  const checks = await api<{ id: number; status: string }[]>(await login(ALI), "GET", "/checks");
  const checkId = checks.find((check) => check.status === "pending")!.id;

  // The admin logs in with a password and a 2FA code, and approves that check.
  const admin = await (await browser.newContext()).newPage();
  await logIn(admin, ADMIN, ADMIN_PASSWORD);
  // The next 30-second step's code: setup already used the current one, and a code is
  // accepted once only. The API allows one step of clock drift, so this one works now.
  await admin.getByLabel("Code").fill(totp(readFileSync(ADMIN_SECRET_FILE, "utf8"), Date.now() + 30_000));
  await admin.getByRole("button", { name: "Log in" }).click();
  await admin.getByRole("button", { name: "Bank admin" }).click();
  await admin.getByRole("tab", { name: "Check deposits" }).click();
  const card = admin.locator("li.review-card").filter({ hasText: `check #${checkId},` });
  await card.getByRole("button", { name: "Approve and credit" }).click();
  const approvedAt = Date.now();

  // Ali's page, still open and never reloaded, shows it within 2 seconds.
  await expect(ali.getByText("Your check for 350.00 MAD was approved").first()).toBeVisible({ timeout: 2_000 });
  expect(Date.now() - approvedAt).toBeLessThan(2_000);
  await expect(ali.getByRole("button", { name: /^Notifications, \d+ new$/ })).toBeVisible();
});
