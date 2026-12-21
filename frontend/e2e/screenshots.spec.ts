// The README's pictures, taken by a script instead of by hand, so they can be redone
// after any change to the screens: `npm run screenshots` (see e2e/README.md).
//
// One story, like the end-to-end test: Ali uses every screen, sends money and deposits a
// check, the bank approves it, and Ali's open page shows the news. Each screen is saved
// to docs/images/screens; the story's key moments are also saved as frames, which
// scripts/make_demo_gif.py turns into docs/images/demo.gif.

import { readFileSync } from "node:fs";

import { type Browser, type Page, expect, test } from "@playwright/test";

import { ADMIN_SECRET_FILE } from "./global-setup";
import { ADMIN, ADMIN_PASSWORD, ALI, PASSWORD, SARA, api, checkPhoto, login, totp } from "./helpers";

const SCREENS = "../docs/images/screens";
const FRAMES = "test-results/demo-frames";
const DESKTOP = { width: 1280, height: 800 };
let frame = 0;

/** A still for the README. The pause lets the last fade or slide finish. */
async function shot(page: Page, name: string) {
  await page.waitForTimeout(500);
  await page.screenshot({ path: `${SCREENS}/${name}.png` });
}

/** One picture of the demo GIF, numbered in the order they happen. */
async function gifFrame(page: Page) {
  await page.waitForTimeout(400);
  frame += 1;
  await page.screenshot({ path: `${FRAMES}/${String(frame).padStart(2, "0")}.png` });
}

async function newPage(browser: Browser, size = DESKTOP): Promise<Page> {
  const context = await browser.newContext({ viewport: size, colorScheme: "light", reducedMotion: "reduce" });
  return context.newPage();
}

async function go(page: Page, label: string) {
  await page.getByRole("button", { name: label, exact: true }).first().click();
}

test("every screen, and the frames of the demo", async ({ browser }) => {
  test.setTimeout(300_000);

  // A message to the bank, so the bank's inbox has a conversation to show.
  const aliToken = await login(ALI);
  await api(aliToken, "POST", "/messages", { body: "Hello, can I raise my daily limit for rent next month?" });
  const sarasAccount = (await api<{ id: number }[]>(await login(SARA), "GET", "/wallets"))[0]!.id;

  // Logging in.
  const ali = await newPage(browser);
  await ali.goto("/");
  await expect(ali.getByRole("heading", { name: "Welcome back" })).toBeVisible();
  await shot(ali, "login");
  await ali.getByLabel("Email").fill(ALI);
  await ali.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await gifFrame(ali);
  await ali.getByRole("button", { name: "Log in" }).click();

  // The dashboard and one account.
  await expect(ali.getByRole("heading", { name: "Your accounts" }).first()).toBeVisible();
  await shot(ali, "dashboard");
  await gifFrame(ali);
  await ali.locator(".account-row").first().click();
  await expect(ali.getByRole("heading", { name: "Activity" })).toBeVisible();
  await shot(ali, "account");
  await ali.locator(".movement").first().click();
  await expect(ali.getByRole("dialog")).toBeVisible();
  await shot(ali, "receipt");
  await ali.keyboard.press("Escape");

  // A transfer to Sara: the form, the review with her name, and the result.
  await go(ali, "Transfer");
  await ali.getByLabel("To account number").fill(String(sarasAccount));
  await ali.getByLabel("Amount in MAD").fill("250");
  await ali.getByLabel(/^Note/).fill("Dinner on Friday");
  await shot(ali, "transfer");
  await gifFrame(ali);
  await ali.getByRole("button", { name: "Continue" }).click();
  await expect(ali.getByRole("heading", { name: "Check and confirm" })).toBeVisible();
  await shot(ali, "transfer-review");
  await gifFrame(ali);
  await ali.getByRole("button", { name: /^Send 250\.00/ }).click();
  await expect(ali.getByRole("heading", { name: "Money sent" })).toBeVisible();
  await gifFrame(ali);

  // Payments, cards, insights.
  await go(ali, "Payments");
  await expect(ali.getByRole("tab", { name: "Requests" })).toBeVisible();
  await shot(ali, "payments-requests");
  await ali.getByRole("tab", { name: "Scheduled" }).click();
  await shot(ali, "payments-scheduled");
  await ali.getByRole("tab", { name: "Payees" }).click();
  await shot(ali, "payments-payees");
  await go(ali, "Cards");
  await expect(ali.getByRole("heading", { name: "Cards", exact: true })).toBeVisible();
  await shot(ali, "cards");
  await go(ali, "Insights");
  await expect(ali.getByRole("heading", { name: "Where the money went" })).toBeVisible();
  await shot(ali, "insights");

  // Help: a ready answer, then the messages with the bank.
  await go(ali, "Help");
  await ali.getByPlaceholder(/Ask a question/).fill("When will my check clear?");
  await ali.keyboard.press("Enter");
  await expect(ali.getByText(/A check stays "Pending"/)).toBeVisible();
  await shot(ali, "help");
  await ali.getByRole("tab", { name: "Messages" }).click();
  await expect(ali.getByText("Hello, can I raise my daily limit").first()).toBeVisible();
  await shot(ali, "help-messages");
  await go(ali, "Settings");
  await expect(ali.getByRole("heading", { name: "Recent sign-ins and changes" })).toBeVisible();
  await shot(ali, "settings");

  // A check deposit, with a photo of each side.
  await go(ali, "Deposit");
  await ali.getByLabel("Amount on the check, in MAD").fill("350");
  const files = ali.locator('input[type="file"]');
  await files.nth(0).setInputFiles({ name: "front.png", mimeType: "image/png", buffer: checkPhoto() });
  await files.nth(1).setInputFiles({ name: "back.png", mimeType: "image/png", buffer: checkPhoto() });
  await shot(ali, "deposit");
  await gifFrame(ali);
  await ali.getByRole("button", { name: "Deposit check" }).click();
  await expect(ali.getByRole("heading", { name: "Check received" })).toBeVisible();
  await gifFrame(ali);
  const checks = await api<{ id: number; amount: number; status: string }[]>(aliToken, "GET", "/checks");
  const checkId = checks.find((check) => check.status === "pending" && check.amount === 35_000)!.id;

  // The same dashboard in the dark theme, and in Arabic, right to left (once the
  // English toast from the deposit has gone).
  await go(ali, "Dashboard");
  await expect(ali.locator(".toast")).toHaveCount(0);
  await ali.getByRole("button", { name: "Dark mode" }).click();
  await expect(ali.getByRole("heading", { name: "Your accounts" }).first()).toBeVisible();
  await shot(ali, "dashboard-dark");
  await ali.getByRole("button", { name: "Dark mode" }).click();
  await go(ali, "Settings");
  await ali.getByRole("button", { name: "العربية" }).click();
  await go(ali, "الرئيسية");
  await expect(ali.getByRole("heading", { name: "حساباتك" }).first()).toBeVisible();
  await shot(ali, "dashboard-arabic");
  await go(ali, "الإعدادات");
  await ali.getByRole("button", { name: "English" }).click();
  await go(ali, "Dashboard");

  // The bank: an admin logs in with a 2FA code and approves the check.
  const admin = await newPage(browser);
  await admin.goto("/");
  await admin.getByLabel("Email").fill(ADMIN);
  await admin.getByLabel("Password", { exact: true }).fill(ADMIN_PASSWORD);
  await admin.getByRole("button", { name: "Log in" }).click();
  // The next 30-second step's code: a code is accepted once only (see bank.spec.ts).
  await admin.getByLabel("Code").fill(totp(readFileSync(ADMIN_SECRET_FILE, "utf8"), Date.now() + 30_000));
  await admin.getByRole("button", { name: "Log in" }).click();
  await go(admin, "Bank admin");
  await expect(admin.getByRole("tab", { name: "Fraud alerts" })).toBeVisible();
  await shot(admin, "admin-alerts");
  await admin.getByRole("tab", { name: "Check deposits" }).click();
  const card = admin.locator("li.review-card").filter({ hasText: `check #${checkId},` });
  await expect(card.locator("img")).toHaveCount(2); // both photos loaded
  await shot(admin, "admin-checks");
  await gifFrame(admin);
  await admin.getByRole("tab", { name: "Messages" }).click();
  await admin.locator("button.inbox-item").filter({ hasText: ALI }).first().click();
  await shot(admin, "admin-messages");
  await admin.getByRole("tab", { name: "Limits" }).click();
  await shot(admin, "admin-limits");
  await admin.getByRole("tab", { name: "Check deposits" }).click();
  await card.getByRole("button", { name: "Approve and credit" }).click();

  // Ali's page, never reloaded, hears about it at once.
  await expect(ali.getByText(/^Your check for 350\.00 MAD was approved/).first()).toBeVisible({ timeout: 5_000 });
  await ali.getByRole("button", { name: /^Notifications/ }).click();
  await gifFrame(ali);

  // On a phone.
  const phone = await newPage(browser, { width: 390, height: 844 });
  await phone.goto("/");
  await phone.getByLabel("Email").fill(ALI);
  await phone.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await phone.getByRole("button", { name: "Log in" }).click();
  await expect(phone.getByRole("heading", { name: "Your accounts" }).first()).toBeVisible();
  await shot(phone, "phone");
});
