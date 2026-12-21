import { describe, expect, it, vi } from "vitest";

import { Api, ApiError } from "./api";

type Call = { url: string; init: RequestInit };

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

/** A fake server: each handler gets the request and returns a response. */
function fakeServer(handler: (call: Call) => Response | Promise<Response>) {
  const calls: Call[] = [];
  const fetchImpl = vi.fn(async (url: RequestInfo | URL, init?: RequestInit) => {
    const call = { url: String(url), init: init ?? {} };
    calls.push(call);
    return handler(call);
  });
  return { calls, fetchImpl: fetchImpl as unknown as typeof fetch };
}

// In cookie mode the API never puts the refresh token in the body.
const tokens = (n: number) => ({
  access_token: `access-${n}`,
  refresh_token: null,
  expires_in: 900,
});

const header = (call: Call, name: string) =>
  (call.init.headers as Record<string, string> | undefined)?.[name];

async function loggedInApi(handler: (call: Call) => Response | Promise<Response>) {
  const server = fakeServer((call) =>
    call.url.endsWith("/auth/login") ? json(200, tokens(1)) : handler(call),
  );
  const onSessionEnd = vi.fn();
  const api = new Api("/api", onSessionEnd, server.fetchImpl);
  await api.login("ali@example.com", "a-long-password");
  return { api, onSessionEnd, calls: server.calls };
}

describe("Api", () => {
  it("logs in with a form post and sends the token afterwards", async () => {
    const { api, calls } = await loggedInApi(() =>
      json(200, [{ id: 1, currency: "MAD", status: "active", balance: 100 }]),
    );
    await api.wallets();

    expect(calls[0]!.init.body).toBeInstanceOf(URLSearchParams);
    expect(String(calls[0]!.init.body)).toBe("username=ali%40example.com&password=a-long-password");
    expect(header(calls[1]!, "Authorization")).toBe("Bearer access-1");
  });

  it("returns the 2FA challenge without logging in", async () => {
    const { fetchImpl } = fakeServer(() =>
      json(200, { two_factor_required: true, mfa_token: "mfa", expires_in: 300 }),
    );
    const api = new Api("/api", () => {}, fetchImpl);

    const result = await api.login("ali@example.com", "a-long-password");

    expect(result).toEqual({ two_factor_required: true, mfa_token: "mfa", expires_in: 300 });
    expect(api.loggedIn).toBe(false);
  });

  it("turns the API's error shape into an ApiError", async () => {
    const { api } = await loggedInApi(() =>
      json(409, { error: { code: "insufficient_funds", message: "Insufficient funds", request_id: "x" } }),
    );

    const error = await api.transfer(1, 2, 100, "key").catch((e: unknown) => e);

    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 409, code: "insufficient_funds" });
  });

  it("refreshes an expired token and retries with the same Idempotency-Key", async () => {
    let accessToken = "access-1";
    const { api, calls } = await loggedInApi((call) => {
      if (call.url.endsWith("/auth/refresh")) {
        accessToken = "access-2";
        return json(200, tokens(2));
      }
      return header(call, "Authorization") === `Bearer ${accessToken}` && accessToken === "access-2"
        ? json(201, { id: 9 })
        : json(401, { error: { code: "invalid_token", message: "Expired" } });
    });

    const transfer = await api.transfer(1, 2, 100, "same-key-123", "Rent");

    expect(transfer).toEqual({ id: 9 });
    const payments = calls.filter((c) => c.url.endsWith("/transfers"));
    expect(payments).toHaveLength(2);
    expect(payments.map((c) => header(c, "Idempotency-Key"))).toEqual(["same-key-123", "same-key-123"]);
  });

  it("refreshes once when several requests expire together", async () => {
    let refreshed = false;
    const { api, calls } = await loggedInApi(async (call) => {
      if (call.url.endsWith("/auth/refresh")) {
        await new Promise((resolve) => setTimeout(resolve, 10));
        refreshed = true;
        return json(200, tokens(2));
      }
      return refreshed ? json(200, []) : json(401, { error: { code: "invalid_token", message: "" } });
    });

    await Promise.all([api.wallets(), api.wallets(), api.wallets()]);

    // Three refreshes would send the same refresh token three times, and the server
    // would end every session as if it had been stolen.
    expect(calls.filter((c) => c.url.endsWith("/auth/refresh"))).toHaveLength(1);
  });

  it("doesn't refresh or retry when a 401 is about a wrong code", async () => {
    const { api, calls, onSessionEnd } = await loggedInApi(() =>
      json(401, { error: { code: "invalid_two_factor_code", message: "Invalid code" } }),
    );

    await expect(api.enableTwoFactor("123456")).rejects.toMatchObject({ code: "invalid_two_factor_code" });

    expect(calls.filter((c) => c.url.endsWith("/auth/2fa/enable"))).toHaveLength(1);
    expect(calls.some((c) => c.url.endsWith("/auth/refresh"))).toBe(false);
    expect(onSessionEnd).not.toHaveBeenCalled();
  });

  it("asks for the cookie on login, refresh and logout, and sends no refresh token itself", async () => {
    const { api, calls } = await loggedInApi((call) =>
      call.url.endsWith("/auth/refresh") ? json(200, tokens(2)) : new Response(null, { status: 204 }),
    );

    await api.resume();
    await api.logout();

    const [login, refresh, logout] = calls;
    expect(header(login!, "X-Session-Cookie")).toBe("true");
    expect(header(refresh!, "X-Session-Cookie")).toBe("true");
    expect(refresh!.init.body).toBeUndefined();
    expect(header(logout!, "X-Session-Cookie")).toBe("true");
    expect(logout!.init.body).toBe("{}");
    expect(header(logout!, "Authorization")).toBe("Bearer access-2");
    expect(api.loggedIn).toBe(false);
  });

  it("resumes a session after a reload from the cookie alone", async () => {
    const { calls, fetchImpl } = fakeServer((call) =>
      call.url.endsWith("/auth/refresh") ? json(200, tokens(5)) : json(200, { id: 1 }),
    );
    const api = new Api("/api", () => {}, fetchImpl);

    expect(await api.resume()).toBe(true);
    await api.me();

    expect(header(calls[1]!, "Authorization")).toBe("Bearer access-5");
  });

  it("stays logged out when there is no session to resume", async () => {
    const { fetchImpl } = fakeServer(() => json(401, { error: { code: "invalid_refresh_token", message: "" } }));
    const api = new Api("/api", () => {}, fetchImpl);

    expect(await api.resume()).toBe(false);
    expect(api.loggedIn).toBe(false);
  });

  it("refreshes under a lock shared by every tab", async () => {
    const held: string[] = [];
    const request = vi.fn((name: string, work: () => Promise<boolean>) => {
      held.push(name);
      return work();
    });
    vi.stubGlobal("navigator", { ...navigator, locks: { request } });
    const { fetchImpl } = fakeServer(() => json(200, tokens(3)));

    await new Api("/api", () => {}, fetchImpl).resume();

    expect(held).toEqual(["securewallet-refresh"]);
    vi.unstubAllGlobals();
  });

  it("ends the session when the refresh is refused", async () => {
    const { api, onSessionEnd } = await loggedInApi(() =>
      json(401, { error: { code: "invalid_token", message: "Session ended" } }),
    );

    await expect(api.wallets()).rejects.toMatchObject({ status: 401 });
    expect(onSessionEnd).toHaveBeenCalledOnce();
    expect(api.loggedIn).toBe(false);
  });
});
