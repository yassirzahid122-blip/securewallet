// The only module that talks to the API.
//
// Tokens live in memory only, never in localStorage: a script injected into the page
// could read localStorage, and a stolen refresh token keeps working for days. The cost
// is that reloading the page logs you out.

export type Tokens = { access_token: string; refresh_token: string; expires_in: number };
export type Challenge = { two_factor_required: true; mfa_token: string; expires_in: number };
export type User = {
  id: number;
  email: string;
  full_name: string | null;
  two_factor_enabled: boolean;
  is_admin: boolean;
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
  kind: "deposit" | "transfer_in" | "transfer_out";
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
};

export class Api {
  private tokens: Tokens | null = null;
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
    return this.tokens !== null;
  }

  async login(email: string, password: string): Promise<Tokens | Challenge> {
    const result = await this.request<Tokens | Challenge>("POST", "/auth/login", {
      form: { username: email, password },
      auth: false,
    });
    if ("access_token" in result) this.tokens = result;
    return result;
  }

  async loginWithCode(mfaToken: string, code: string): Promise<void> {
    this.tokens = await this.request<Tokens>("POST", "/auth/login/2fa", {
      json: { mfa_token: mfaToken, code },
      auth: false,
    });
  }

  async logout(): Promise<void> {
    const refresh = this.tokens?.refresh_token;
    try {
      await this.request("POST", "/auth/logout", { json: { refresh_token: refresh } });
    } finally {
      this.tokens = null;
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
  transfer(from: number, to: number, amount: number, key: string, code?: string, note?: string) {
    const headers: Record<string, string> = { "Idempotency-Key": key };
    if (code) headers["X-TOTP-Code"] = code;
    return this.request<Transfer>("POST", "/transfers", {
      json: { from_wallet_id: from, to_wallet_id: to, amount, note: note?.trim() || null },
      headers,
    });
  }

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
    this.tokens = null;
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
  conversations = () => this.request<Conversation[]>("GET", "/admin/messages");
  conversation = (customerId: number) => this.request<Message[]>("GET", `/admin/messages/${customerId}`);
  answer = (customerId: number, body: string) =>
    this.request<Message>("POST", `/admin/messages/${customerId}`, { json: { body } });

  private async blob(path: string): Promise<Blob> {
    let response = await this.send("GET", path, {});
    if (response.status === 401 && this.tokens && (await isTokenError(response)) && (await this.refresh())) {
      response = await this.send("GET", path, {});
    }
    if (!response.ok) return this.read<Blob>(response);
    return response.blob();
  }

  private async request<T>(method: string, path: string, options: RequestOptions = {}): Promise<T> {
    const response = await this.send(method, path, options);
    // Only an expired or revoked token is worth a refresh. A 401 for a wrong 2FA code or
    // password must reach the user as it is: retrying would send the same wrong code twice.
    if (response.status === 401 && options.auth !== false && this.tokens && (await isTokenError(response))) {
      // The access token expired (15 minutes). Get a new pair and try once more, with
      // the same headers, so a payment keeps its Idempotency-Key.
      if (await this.refresh()) {
        return this.read<T>(await this.send(method, path, options));
      }
      this.tokens = null;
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
    if (options.auth !== false && this.tokens) {
      headers.Authorization = `Bearer ${this.tokens.access_token}`;
    }
    return this.fetchImpl(this.base + path, { method, headers, body });
  }

  private refresh(): Promise<boolean> {
    this.refreshing ??= (async () => {
      const response = await this.send("POST", "/auth/refresh", {
        json: { refresh_token: this.tokens?.refresh_token },
        auth: false,
      });
      if (!response.ok) return false;
      this.tokens = (await response.json()) as Tokens;
      return true;
    })().finally(() => {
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

async function isTokenError(response: Response): Promise<boolean> {
  const body: unknown = await response.clone().json().catch(() => null);
  return (body as { error?: { code?: string } } | null)?.error?.code === "invalid_token";
}
