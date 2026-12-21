// The only module that talks to the API.
//
// The access token lives in memory only, never in localStorage, where any script
// injected into the page could read it. The refresh token isn't in the page at all: the
// API keeps it in an HttpOnly cookie that scripts can't read, and the browser sends it
// back to /auth by itself. So a reload keeps you logged in: `resume()` swaps the cookie
// for a new access token.

import { msg, t } from "./i18n";

/** `refresh_token` is null here: the web app always asks for the cookie instead. */
export type Tokens = { access_token: string; refresh_token: string | null; expires_in: number };

/** Asks the API to keep the refresh token in an HttpOnly cookie, not in the response. */
const COOKIE_MODE = { "X-Session-Cookie": "true" };
export type Challenge = { two_factor_required: true; mfa_token: string; expires_in: number };
export type User = {
  id: number;
  email: string;
  full_name: string | null;
  two_factor_enabled: boolean;
  is_admin: boolean;
  role: "user" | "support" | "admin";
};
export type AccountType = "checking" | "savings";
export type Wallet = {
  id: number;
  currency: string;
  account_type: AccountType;
  nickname: string | null;
  status: string;
  created_at: string;
  balance: number;
  /** The most it can send to other people in any 24 hours, and what it sent in the last 24. */
  daily_limit: number;
  sent_today: number;
  /** A savings goal, if one is set. */
  goal_amount: number | null;
  goal_on: string | null;
};
export type Payee = { id: number; wallet_id: number; nickname: string; name: string | null; created_at: string };
export type Frequency = "once" | "weekly" | "monthly";
export type ScheduledRun = { run_on: string; status: "paid" | "failed"; transfer_id: number | null; error: string | null };
export type Schedule = {
  id: number;
  from_wallet_id: number;
  to_wallet_id: number;
  amount: number;
  note: string | null;
  frequency: Frequency;
  status: "active" | "completed" | "cancelled";
  next_run_on: string | null;
  created_at: string;
  runs: ScheduledRun[];
};
export type MoneyRequest = {
  id: number;
  direction: "incoming" | "outgoing";
  requester_name: string | null;
  payer_name: string | null;
  to_wallet_id: number;
  amount: number;
  note: string | null;
  status: "pending" | "paid" | "declined" | "cancelled";
  transfer_id: number | null;
  created_at: string;
  resolved_at: string | null;
};
export type Card = {
  id: number;
  wallet_id: number;
  last4: string;
  expires_on: string;
  status: "active" | "frozen";
  payment_limit: number | null;
};
export type Insights = {
  month: string;
  money_in: number;
  money_out: number;
  categories: { name: string; amount: number; count: number }[];
};
/** Something that happened to you, sent live by the API. The app writes its text. */
export type Notice = {
  kind: "money_received" | "request_received" | "request_paid" | "check_approved" | "check_rejected" | "message_answered";
  at: string;
  amount?: number;
  name?: string | null;
  note?: string | null;
  wallet_id?: number;
  check_id?: number;
  message_id?: number;
};
export type CheckStatus = "pending" | "approved" | "rejected";
export type Check = {
  id: number;
  wallet_id: number;
  amount: number;
  status: CheckStatus;
  rejection_reason: string | null;
  created_at: string;
  reviewed_at: string | null;
};
export type AdminCheck = Check & { user_id: number; user_email: string };
export type Message = { id: number; from_bank: boolean; body: string; created_at: string };
export type Conversation = {
  customer_id: number;
  customer_email: string;
  last_at: string;
  last_from_bank: boolean;
  count: number;
};
export type Transfer = {
  id: number;
  kind: string;
  from_wallet_id: number;
  to_wallet_id: number;
  amount: number;
  note: string | null;
  status: string;
  created_at: string;
};
export type HistoryItem = {
  entry_id: number;
  transfer_id: number;
  kind: "deposit" | "transfer_in" | "transfer_out" | "card_payment";
  amount: number;
  counterparty_wallet_id: number | null;
  /** The other person's short name ("Sara B."), if they set one. */
  counterparty_name: string | null;
  note: string | null;
  created_at: string;
};
/** Who a wallet number belongs to, checked before paying it. */
export type Recipient = { wallet_id: number; currency: string; name: string | null };
export type Activity = { action: string; created_at: string; ip: string | null; user_agent: string | null };
export type TwoFactorSetup = { secret: string; otpauth_uri: string; qr_code_svg: string };
export type Alert = {
  id: number;
  created_at: string;
  rule: string;
  user_id: number;
  user_email: string;
  wallet_id: number;
  transfer_id: number;
  details: Record<string, unknown>;
  reviewed_at: string | null;
  resolution: string | null;
};

/**
 * The API's fixed error sentences (app/api, app/services), listed so the app has them in
 * French and Arabic: t(caught.message) shows the translation, and any sentence not listed
 * (one with a live figure in it, say) falls back to the API's English.
 */
export const API_MESSAGES = [
  msg("Admins only"),
  msg("Not authenticated"),
  msg("Bank staff only"),
  msg("Admin routes need a login with a 2FA code"),
  msg("Alert not found"),
  msg("Alert was already reviewed"),
  msg("Cannot transfer to the same wallet"),
  msg("Card not found"),
  msg("Cards are for checking accounts"),
  msg("Check not found"),
  msg("Customer not found"),
  msg("Each photo must be 5 MB or less"),
  msg("Email already registered"),
  msg("Goals are for savings accounts"),
  msg("Incorrect email or password"),
  msg("Incorrect password or code"),
  msg("Incorrect password"),
  msg("Insufficient funds"),
  msg("Internal server error"),
  msg("Invalid code"),
  msg("Invalid or expired code"),
  msg("No other account has this number"),
  msg("No other customer has this account number"),
  msg("No other customer's account has this number"),
  msg("No wallet has this number"),
  msg("Payee not found"),
  msg("Photos must be JPEG or PNG images of the check"),
  msg("Recipient wallet not found"),
  msg("Request is invalid"),
  msg("Request not found"),
  msg("Scheduled transfer not found"),
  msg("The account is frozen"),
  msg("The first payment must be today or later"),
  msg("The goal date must be in the future"),
  msg("This account already has a card"),
  msg("This account is already a payee"),
  msg("This card is frozen"),
  msg("This check was already deposited"),
  msg("This check was already reviewed"),
  msg("This request was already answered"),
  msg("Too many requests, try again later"),
  msg("Wallet is not active"),
  msg("Wallet not found"),
  msg("Wallets use different currencies"),
];

/** What to tell the person when a call fails: the API's own message, or that it's unreachable. */
export function problem(caught: unknown): string {
  return caught instanceof ApiError
    ? t(caught.message) // the API's English sentence, translated when the app knows it
    : t("Can't reach the server. Check your connection and try again.");
}

/** The most history the API gives in one page. The home screen loads one page. */
export const HISTORY_LIMIT = 100;

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
  ) {
    super(message);
  }
}

type RequestOptions = {
  json?: unknown;
  multipart?: FormData;
  form?: Record<string, string>;
  headers?: Record<string, string>;
  auth?: boolean;
  signal?: AbortSignal;
};

export class Api {
  private accessToken: string | null = null;
  // One refresh at a time. Each refresh token works once, and sending a spent one is
  // treated as theft, which ends every session. So if three requests get a 401 at the
  // same moment, they all wait for the same refresh instead of starting three.
  private refreshing: Promise<boolean> | null = null;

  constructor(
    private readonly base = "/api",
    private readonly onSessionEnd: () => void = () => {},
    private readonly fetchImpl: typeof fetch = (...args) => fetch(...args),
  ) {}

  get loggedIn(): boolean {
    return this.accessToken !== null;
  }

  async login(email: string, password: string): Promise<Tokens | Challenge> {
    const result = await this.request<Tokens | Challenge>("POST", "/auth/login", {
      form: { username: email, password },
      headers: COOKIE_MODE,
      auth: false,
    });
    if ("access_token" in result) this.accessToken = result.access_token;
    return result;
  }

  async loginWithCode(mfaToken: string, code: string): Promise<void> {
    const tokens = await this.request<Tokens>("POST", "/auth/login/2fa", {
      json: { mfa_token: mfaToken, code },
      headers: COOKIE_MODE,
      auth: false,
    });
    this.accessToken = tokens.access_token;
  }

  /** After a reload: a new access token from the cookie, if the session is still alive. */
  resume(): Promise<boolean> {
    return this.refresh();
  }

  async logout(): Promise<void> {
    try {
      // The API ends the session the cookie belongs to, and deletes the cookie.
      await this.request("POST", "/auth/logout", { json: {}, headers: COOKIE_MODE });
    } finally {
      this.accessToken = null;
    }
  }

  me = () => this.request<User>("GET", "/auth/me");
  wallets = () => this.request<Wallet[]>("GET", "/wallets");
  openAccount = (accountType: AccountType, nickname: string) =>
    this.request<Wallet>("POST", "/wallets", {
      json: { currency: "MAD", account_type: accountType, nickname: nickname.trim() || null },
    });
  history = (walletId: number) =>
    this.request<HistoryItem[]>("GET", `/wallets/${walletId}/history?limit=${HISTORY_LIMIT}`);
  recipient = (walletId: number) => this.request<Recipient>("GET", `/wallets/${walletId}/recipient`);
  updateName = (fullName: string) =>
    this.request<User>("PATCH", "/auth/me", { json: { full_name: fullName } });
  activity = () => this.request<Activity[]>("GET", "/auth/activity?limit=10");

  /** `key` must stay the same on every retry of one payment: that's what stops a double charge. */
  transfer(from: number, to: number, amount: number, key: string, note?: string) {
    const headers: Record<string, string> = { "Idempotency-Key": key };
    return this.request<Transfer>("POST", "/transfers", {
      json: { from_wallet_id: from, to_wallet_id: to, amount, note: note?.trim() || null },
      headers,
    });
  }

  setGoal = (walletId: number, amount: number, targetOn: string | null) =>
    this.request<Wallet>("PUT", `/wallets/${walletId}/goal`, { json: { amount, target_on: targetOn } });
  clearGoal = (walletId: number) => this.request<Wallet>("DELETE", `/wallets/${walletId}/goal`);
  /** A month's PDF statement, made by the API from the ledger. `month` is "2026-12". */
  statement = (walletId: number, month: string) => this.blob(`/wallets/${walletId}/statement?month=${month}`);

  payees = () => this.request<Payee[]>("GET", "/payees");
  addPayee = (walletId: number, nickname: string) =>
    this.request<Payee>("POST", "/payees", { json: { wallet_id: walletId, nickname: nickname.trim() } });
  renamePayee = (id: number, nickname: string) =>
    this.request<Payee>("PATCH", `/payees/${id}`, { json: { nickname: nickname.trim() } });
  removePayee = (id: number) => this.request<void>("DELETE", `/payees/${id}`);

  schedules = () => this.request<Schedule[]>("GET", "/scheduled-transfers");
  schedule = (from: number, to: number, amount: number, frequency: Frequency, startOn: string, note?: string) =>
    this.request<Schedule>("POST", "/scheduled-transfers", {
      json: { from_wallet_id: from, to_wallet_id: to, amount, frequency, start_on: startOn, note: note?.trim() || null },
    });
  cancelSchedule = (id: number) => this.request<Schedule>("POST", `/scheduled-transfers/${id}/cancel`);

  requests = () => this.request<MoneyRequest[]>("GET", "/requests");
  askForMoney = (to: number, payer: number, amount: number, note?: string) =>
    this.request<MoneyRequest>("POST", "/requests", {
      json: { to_wallet_id: to, payer_wallet_id: payer, amount, note: note?.trim() || null },
    });
  payRequest = (id: number, from: number) =>
    this.request<MoneyRequest>("POST", `/requests/${id}/pay`, { json: { from_wallet_id: from } });
  declineRequest = (id: number) => this.request<MoneyRequest>("POST", `/requests/${id}/decline`);
  cancelRequest = (id: number) => this.request<MoneyRequest>("POST", `/requests/${id}/cancel`);

  cards = () => this.request<Card[]>("GET", "/cards");
  issueCard = (walletId: number) => this.request<Card>("POST", `/wallets/${walletId}/card`);
  freezeCard = (id: number, frozen: boolean) =>
    this.request<Card>("POST", `/cards/${id}/${frozen ? "freeze" : "unfreeze"}`);
  setCardLimit = (id: number, limit: number | null) =>
    this.request<Card>("PUT", `/cards/${id}/limit`, { json: { payment_limit: limit } });
  /** A pretend card payment at a shop. `key` works as for transfers. */
  payWithCard = (id: number, merchant: string, amount: number, key: string) =>
    this.request<Transfer>("POST", `/cards/${id}/payments`, {
      json: { merchant: merchant.trim(), amount },
      headers: { "Idempotency-Key": key },
    });

  notifications = () => this.request<Notice[]>("GET", "/notifications");

  /**
   * Reads the live event stream until it ends (its token expired, the line dropped) or
   * `signal` aborts. The caller opens it again: each time with the current token.
   *
   * fetch, not EventSource: EventSource can't send an Authorization header, and putting
   * the token in the URL would leave it in server logs and the browser history.
   */
  async listen(onNotice: (notice: Notice) => void, signal: AbortSignal): Promise<void> {
    let response = await this.send("GET", "/events", { signal });
    if (response.status === 401 && this.accessToken && (await isTokenError(response)) && (await this.refresh())) {
      response = await this.send("GET", "/events", { signal });
    }
    if (!response.ok || !response.body) {
      await this.read(response);
      return;
    }
    const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
    let buffer = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) return;
      const parsed = parseEvents(buffer + value);
      buffer = parsed.rest;
      parsed.data.forEach((data) => onNotice(JSON.parse(data) as Notice));
    }
  }

  insights = (month: string) => this.request<Insights>("GET", `/insights?month=${month}`);

  depositCheck = (walletId: number, amount: number, front: Blob, back: Blob) => {
    const form = new FormData();
    form.append("wallet_id", String(walletId));
    form.append("amount", String(amount));
    form.append("front", front, "front.jpg");
    form.append("back", back, "back.jpg");
    return this.request<Check>("POST", "/checks", { multipart: form });
  };
  checks = () => this.request<Check[]>("GET", "/checks");
  /** Photos need the login token, so they're fetched here and shown from a blob: URL. */
  checkPhoto = (id: number, side: "front" | "back") => this.blob(`/checks/${id}/${side}`);

  messages = () => this.request<Message[]>("GET", "/messages");
  sendMessage = (body: string) => this.request<Message>("POST", "/messages", { json: { body } });

  startTwoFactor = () => this.request<TwoFactorSetup>("POST", "/auth/2fa/setup");
  enableTwoFactor = (code: string) =>
    this.request<void>("POST", "/auth/2fa/enable", { json: { code } });
  disableTwoFactor = (password: string, code: string) =>
    this.request<void>("POST", "/auth/2fa/disable", { json: { password, code } });

  /** The API ends every session after a password change, so this client forgets its tokens too. */
  async changePassword(currentPassword: string, newPassword: string, code?: string): Promise<void> {
    await this.request<void>("POST", "/auth/password", {
      json: { current_password: currentPassword, new_password: newPassword, code: code || null },
    });
    this.accessToken = null;
  }

  alerts = (status: "open" | "reviewed") =>
    this.request<Alert[]>("GET", `/admin/alerts?status=${status}`);
  reviewAlert = (id: number, resolution: "confirmed" | "dismissed", freezeWallet: boolean) =>
    this.request<unknown>("POST", `/admin/alerts/${id}/review`, {
      json: { resolution, freeze_wallet: freezeWallet },
    });

  adminChecks = (status: CheckStatus) => this.request<AdminCheck[]>("GET", `/admin/checks?status=${status}`);
  adminCheckPhoto = (id: number, side: "front" | "back") => this.blob(`/admin/checks/${id}/${side}`);
  approveCheck = (id: number) => this.request<AdminCheck>("POST", `/admin/checks/${id}/approve`);
  rejectCheck = (id: number, reason: string) =>
    this.request<AdminCheck>("POST", `/admin/checks/${id}/reject`, { json: { reason } });
  setDailyLimit = (walletId: number, limit: number | null) =>
    this.request<{ id: number; daily_limit: number; custom: boolean }>("PUT", `/admin/wallets/${walletId}/daily-limit`, {
      json: { daily_limit: limit },
    });
  conversations = () => this.request<Conversation[]>("GET", "/admin/messages");
  conversation = (customerId: number) => this.request<Message[]>("GET", `/admin/messages/${customerId}`);
  answer = (customerId: number, body: string) =>
    this.request<Message>("POST", `/admin/messages/${customerId}`, { json: { body } });

  private async blob(path: string): Promise<Blob> {
    let response = await this.send("GET", path, {});
    if (response.status === 401 && this.accessToken && (await isTokenError(response)) && (await this.refresh())) {
      response = await this.send("GET", path, {});
    }
    if (!response.ok) return this.read<Blob>(response);
    return response.blob();
  }

  private async request<T>(method: string, path: string, options: RequestOptions = {}): Promise<T> {
    const response = await this.send(method, path, options);
    // Only an expired or revoked token is worth a refresh. A 401 for a wrong 2FA code or
    // password must reach the user as it is: retrying would send the same wrong code twice.
    if (response.status === 401 && options.auth !== false && this.accessToken && (await isTokenError(response))) {
      // The access token expired (15 minutes). Get a new pair and try once more, with
      // the same headers, so a payment keeps its Idempotency-Key.
      if (await this.refresh()) {
        return this.read<T>(await this.send(method, path, options));
      }
      this.accessToken = null;
      this.onSessionEnd();
    }
    return this.read<T>(response);
  }

  private send(method: string, path: string, options: RequestOptions): Promise<Response> {
    const headers: Record<string, string> = { ...options.headers };
    let body: BodyInit | undefined;
    if (options.json !== undefined) {
      headers["Content-Type"] = "application/json";
      body = JSON.stringify(options.json);
    } else if (options.multipart) {
      // No Content-Type here: the browser sets it, with the boundary between the parts.
      body = options.multipart;
    } else if (options.form) {
      body = new URLSearchParams(options.form);
    }
    if (options.auth !== false && this.accessToken) {
      headers.Authorization = `Bearer ${this.accessToken}`;
    }
    return this.fetchImpl(this.base + path, { method, headers, body, signal: options.signal });
  }

  private refresh(): Promise<boolean> {
    this.refreshing ??= oneTabAtATime(async () => {
      // No body: the browser sends the cookie, and the new one comes back in a cookie.
      const response = await this.send("POST", "/auth/refresh", { headers: COOKIE_MODE, auth: false });
      if (!response.ok) return false;
      this.accessToken = ((await response.json()) as Tokens).access_token;
      return true;
    }).finally(() => {
      this.refreshing = null;
    });
    return this.refreshing;
  }

  private async read<T>(response: Response): Promise<T> {
    if (response.status === 204) return undefined as T;
    const body: unknown = await response.json().catch(() => null);
    if (!response.ok) {
      const error = (body as { error?: { code: string; message: string } } | null)?.error;
      throw new ApiError(
        response.status,
        error?.code ?? "unexpected_error",
        error?.message ?? `The server answered ${response.status}`,
      );
    }
    return body as T;
  }
}

/**
 * Splits Server-Sent Events text into the `data` of each complete event. An event ends
 * with a blank line; an unfinished one comes back as `rest`, to join the next chunk.
 * Comment lines (": keep-alive") and other fields are skipped.
 */
export function parseEvents(text: string): { data: string[]; rest: string } {
  const blocks = text.replace(/\r\n/g, "\n").split("\n\n");
  const rest = blocks.pop() ?? "";
  const data = blocks
    .map((block) =>
      block
        .split("\n")
        .filter((line) => line.startsWith("data:"))
        .map((line) => line.slice(5).replace(/^ /, ""))
        .join("\n"),
    )
    .filter((joined) => joined !== "");
  return { data, rest };
}

/**
 * Runs `work` while holding a lock shared by every tab of the app.
 *
 * Each refresh uses up the cookie's token, and the API treats a second use as theft. Two
 * tabs reloaded together would both send the same cookie, and the second would end every
 * session. With the lock, the second tab waits, and by then the browser holds the new
 * cookie. Browsers without Web Locks just run it.
 */
function oneTabAtATime(work: () => Promise<boolean>): Promise<boolean> {
  const locks = (globalThis.navigator as Navigator | undefined)?.locks;
  return locks ? locks.request("securewallet-refresh", work) : work();
}

async function isTokenError(response: Response): Promise<boolean> {
  const body: unknown = await response.clone().json().catch(() => null);
  return (body as { error?: { code?: string } } | null)?.error?.code === "invalid_token";
}
