import { expect, it } from "vitest";

import { describeAction, describeDevice } from "./devices";

it.each([
  ["Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36", "Chrome on Windows"],
  ["Mozilla/5.0 (Windows NT 10.0) AppleWebKit/537.36 Chrome/131.0 Safari/537.36 Edg/131.0", "Edge on Windows"],
  ["Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 Version/18.1 Mobile/15E148 Safari/604.1", "Safari on iPhone"],
  ["Mozilla/5.0 (X11; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0", "Firefox on Linux"],
  ["curl/8.5.0", "curl"],
  [null, "Unknown device"],
])("describes %s as %s", (userAgent, expected) => {
  expect(describeDevice(userAgent)).toBe(expected);
});

it("flags the events worth a second look", () => {
  expect(describeAction("login.failed")).toEqual({ text: "Failed sign-in", alarm: true });
  expect(describeAction("login.succeeded").alarm).toBe(false);
});
