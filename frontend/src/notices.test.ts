import { expect, it, vi } from "vitest";

import { Api, type Notice, parseEvents } from "./api";
import { noticeText, noticeView } from "./notices";

it("splits a stream into events, keeping an unfinished one for later", () => {
  const first = parseEvents('retry: 3000\n\n: keep-alive\n\nevent: notification\ndata: {"a":1}\n\ndata: {"b"');
  expect(first.data).toEqual(['{"a":1}']);
  expect(first.rest).toBe('data: {"b"');

  const second = parseEvents(`${first.rest}:2}\r\n\r\n`);
  expect(second.data).toEqual(['{"b":2}']);
  expect(second.rest).toBe("");
});

it("reads notices from the live stream with the access token", async () => {
  const chunks = ['event: notification\ndata: {"kind":"check_appro', 'ved","at":"x","amount":150000}\n\n'];
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      chunks.forEach((chunk) => controller.enqueue(new TextEncoder().encode(chunk)));
      controller.close();
    },
  });
  const fetchImpl = vi.fn(async (url: RequestInfo | URL, init?: RequestInit) => {
    if (String(url).endsWith("/auth/refresh")) {
      return new Response(JSON.stringify({ access_token: "access-1", refresh_token: null, expires_in: 900 }));
    }
    expect((init?.headers as Record<string, string>).Authorization).toBe("Bearer access-1");
    return new Response(stream, { headers: { "Content-Type": "text/event-stream" } });
  });
  const api = new Api("/api", () => {}, fetchImpl as unknown as typeof fetch);
  await api.resume();
  const received: Notice[] = [];

  await api.listen((notice) => received.push(notice), new AbortController().signal);

  expect(received).toEqual([{ kind: "check_approved", at: "x", amount: 150_000 }]);
});

it("writes each notice as a sentence and knows where it leads", () => {
  const at = "2026-12-21T10:00:00Z";
  expect(noticeText({ kind: "money_received", at, amount: 25_000, name: "Sara B." })).toBe(
    "Sara B. sent you 250.00 MAD",
  );
  expect(noticeText({ kind: "request_paid", at, amount: 15_000, name: null })).toBe(
    "Someone paid your request for 150.00 MAD",
  );
  expect(noticeText({ kind: "check_rejected", at, amount: 100 })).toBe("Your check for 1.00 MAD wasn't accepted");
  expect(noticeView({ kind: "money_received", at, wallet_id: 2 })).toEqual({ page: "account", id: 2 });
  expect(noticeView({ kind: "request_received", at })).toEqual({ page: "payments", tab: "requests" });
  expect(noticeView({ kind: "message_answered", at })).toEqual({ page: "help", tab: "messages" });
});
