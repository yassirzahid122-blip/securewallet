// Turns a User-Agent into "Chrome on Windows", for the list of recent sign-ins.
// A User-Agent is whatever the client says it is, so this is a hint for a human, never
// a security check (the API's fraud rules treat it the same way).

const BROWSERS: [RegExp, string][] = [
  [/Edg\//, "Edge"],
  [/OPR\/|Opera/, "Opera"],
  [/Firefox\//, "Firefox"],
  [/Chrome\//, "Chrome"],
  [/Safari\//, "Safari"],
  [/curl\//, "curl"],
  [/python-httpx|python-requests/, "a Python script"],
];

const SYSTEMS: [RegExp, string][] = [
  [/Windows/, "Windows"],
  [/iPhone|iPad/, "iPhone"],
  [/Android/, "Android"],
  [/Mac OS X|Macintosh/, "Mac"],
  [/Linux/, "Linux"],
];

export function describeDevice(userAgent: string | null): string {
  if (!userAgent) return "Unknown device";
  // Order matters: Edge and Opera also say "Chrome", and Chrome also says "Safari".
  const browser = BROWSERS.find(([pattern]) => pattern.test(userAgent))?.[1];
  const system = SYSTEMS.find(([pattern]) => pattern.test(userAgent))?.[1];
  if (browser && system) return `${browser} on ${system}`;
  return browser ?? system ?? "Unknown device";
}

const ACTIONS: Record<string, { text: string; alarm: boolean }> = {
  "login.succeeded": { text: "Signed in", alarm: false },
  "login.failed": { text: "Failed sign-in", alarm: true },
  "login.refused_locked": { text: "Sign-in refused, account locked", alarm: true },
  "account.locked": { text: "Account locked for 15 minutes", alarm: true },
  "password.changed": { text: "Password changed", alarm: false },
  "password.change_failed": { text: "Failed password change", alarm: true },
  "two_factor.enabled": { text: "Two-factor login turned on", alarm: false },
  "two_factor.disabled": { text: "Two-factor login turned off", alarm: true },
  "logout.all_devices": { text: "Logged out everywhere", alarm: false },
  "token.reuse_detected": { text: "Stolen session stopped, all sessions ended", alarm: true },
};

/** A plain-words label for an audit action, and whether it deserves a second look. */
export function describeAction(action: string): { text: string; alarm: boolean } {
  return ACTIONS[action] ?? { text: action, alarm: false };
}
