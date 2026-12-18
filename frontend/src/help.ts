// Built-in help: ready answers to the questions customers ask most, found by keywords.
//
// No AI and no server call: the answers are written here, so they're always right about
// this bank's own rules (limits, check holds, 2FA) and cost nothing to run. When nothing
// matches, the help page offers to send the question to the bank as a secure message.

export type HelpTarget = "transfer" | "deposit" | "settings" | "messages" | "dashboard";

export type HelpTopic = {
  id: string;
  question: string;
  answer: string;
  keywords: string[];
  action?: { label: string; target: HelpTarget };
};

export const TOPICS: HelpTopic[] = [
  {
    id: "transfer-own",
    question: "How do I move money between my accounts?",
    answer:
      "Go to Transfer, pick the account to take it from, choose \"My accounts\" and the account to put it in. " +
      "It arrives at once, any time of day, and costs nothing.",
    keywords: ["move", "between", "my accounts", "savings", "own account", "save money", "put aside"],
    action: { label: "Make a transfer", target: "transfer" },
  },
  {
    id: "transfer-someone",
    question: "How do I send money to someone?",
    answer:
      "Go to Transfer, choose \"Someone else\" and enter their account number. Before anything is sent you'll see " +
      "the name on that account, so you can check it's the right person. Payments arrive at once.",
    keywords: ["send", "pay", "transfer", "someone", "friend", "account number", "payment"],
    action: { label: "Send money", target: "transfer" },
  },
  {
    id: "deposit-how",
    question: "How do I deposit a check?",
    answer:
      "Go to Deposit, choose the account, enter the amount written on the check and add a photo of each side. " +
      "Write \"For mobile deposit only\" on the back first. Photos must be JPEG or PNG, up to 5 MB each.",
    keywords: ["deposit", "check", "cheque", "photo", "picture", "scan"],
    action: { label: "Deposit a check", target: "deposit" },
  },
  {
    id: "deposit-wait",
    question: "When will my check money be available?",
    answer:
      "A check stays \"Pending\" until the bank has looked at it, usually within one business day. As soon as it's " +
      "approved, the money is in your account and the check shows \"Approved\" on the Deposit page.",
    keywords: ["pending", "when", "available", "how long", "hold", "waiting", "approved", "clear", "cleared", "check clear"],
    action: { label: "See my checks", target: "deposit" },
  },
  {
    id: "deposit-rejected",
    question: "Why was my check rejected?",
    answer:
      "The reason is written under the check on the Deposit page: most often a blurry photo, an amount that doesn't " +
      "match the check, or a missing signature. No money moved, and you can deposit the same check again.",
    keywords: ["rejected", "refused", "declined", "denied", "blurry"],
    action: { label: "See my checks", target: "deposit" },
  },
  {
    id: "open-account",
    question: "Can I open another account?",
    answer:
      "Yes. On the Dashboard, choose \"Open an account\", pick checking or savings and give it a name, like " +
      "\"Holidays\". You can have up to 5 accounts, and each one has its own number and history.",
    keywords: ["open", "new account", "another account", "second account", "savings account", "goal"],
    action: { label: "Go to the dashboard", target: "dashboard" },
  },
  {
    id: "limits",
    question: "Are there limits on what I can send?",
    answer:
      "You can send up to what's in the account. From 5,000.00 MAD, a payment also asks for a code from your " +
      "authenticator app, so you need two-factor login turned on in Settings. A single check can be up to 50,000.00 MAD.",
    keywords: ["limit", "maximum", "max", "large", "big payment", "5,000", "5000", "how much"],
    action: { label: "Open Settings", target: "settings" },
  },
  {
    id: "two-factor",
    question: "What is two-factor login?",
    answer:
      "A second step after your password: a 6-digit code from an authenticator app on your phone, which changes every " +
      "30 seconds. Someone who learns your password still can't get in without your phone. Turn it on in Settings.",
    keywords: ["two-factor", "2fa", "code", "authenticator", "otp", "verification", "qr"],
    action: { label: "Open Settings", target: "settings" },
  },
  {
    id: "lost-phone",
    question: "I lost the phone with my authenticator app",
    answer:
      "If you're still logged in, turn two-factor login off in Settings and set it up again on your new phone. " +
      "If you can't log in, send us a message from this page on another device and we'll help you get back in.",
    keywords: ["lost", "phone", "stolen phone", "new phone", "changed phone"],
    action: { label: "Message the bank", target: "messages" },
  },
  {
    id: "password",
    question: "How do I change my password?",
    answer:
      "In Settings, under Password. Changing it logs you out everywhere, so anyone using your old password is " +
      "signed out too. Use at least 12 characters.",
    keywords: ["password", "change password", "reset", "forgot"],
    action: { label: "Open Settings", target: "settings" },
  },
  {
    id: "locked",
    question: "My account is locked",
    answer:
      "After 5 wrong passwords or codes in a row, logging in is paused for 15 minutes to stop someone guessing. " +
      "Wait, then try again. If it keeps happening and it wasn't you, change your password and message us.",
    keywords: ["locked", "lock", "blocked", "can't log in", "cannot log in", "wrong password", "too many"],
    action: { label: "Message the bank", target: "messages" },
  },
  {
    id: "frozen",
    question: "Why is my account frozen?",
    answer:
      "The bank froze it after a payment looked unusual. You can still see your money, but you can't send any. " +
      "Send us a message and we'll look at it with you.",
    keywords: ["frozen", "freeze", "suspended", "can't send", "cannot send"],
    action: { label: "Message the bank", target: "messages" },
  },
  {
    id: "fraud",
    question: "I see a payment I don't recognise",
    answer:
      "Change your password in Settings first: that logs out every device. Then send us a message with the date and " +
      "amount of the payment, and we'll investigate it.",
    keywords: ["fraud", "don't recognise", "don't recognize", "unknown payment", "scam", "hacked", "stolen", "suspicious"],
    action: { label: "Message the bank", target: "messages" },
  },
  {
    id: "statement",
    question: "How do I get a statement?",
    answer:
      "Open an account from the Dashboard and choose \"Statement\". It downloads the movements you see, filters " +
      "included, as a spreadsheet file. Each payment also has a receipt you can print.",
    keywords: ["statement", "csv", "excel", "spreadsheet", "export", "receipt", "history"],
    action: { label: "Go to the dashboard", target: "dashboard" },
  },
  {
    id: "fees",
    question: "Are there any fees?",
    answer: "No. Accounts, transfers and check deposits are all free.",
    keywords: ["fee", "fees", "charge", "cost", "price", "free"],
  },
  {
    id: "contact",
    question: "How do I talk to someone at the bank?",
    answer:
      "Send a secure message from the Messages tab on this page. It goes straight to our team, and the answer " +
      "appears in the same conversation.",
    keywords: ["talk", "speak", "person", "human", "agent", "contact", "call", "phone number", "message", "support"],
    action: { label: "Message the bank", target: "messages" },
  },
];

/** The questions shown as buttons before the customer types anything. */
export const SUGGESTED = ["transfer-own", "deposit-how", "deposit-wait", "two-factor", "contact"];

function normalise(text: string): string {
  return ` ${text
    .toLowerCase()
    .replace(/[’']/g, "'")
    .replace(/[^a-z0-9',]+/g, " ")
    .trim()} `;
}

/**
 * The topic that best matches a question, or null. Each keyword found counts; longer
 * keywords count more, so "two-factor" beats a passing "code".
 */
export function findTopic(question: string, topics: HelpTopic[] = TOPICS): HelpTopic | null {
  const text = normalise(question);
  let best: HelpTopic | null = null;
  let bestScore = 0;
  for (const topic of topics) {
    let score = 0;
    for (const keyword of topic.keywords) {
      // Whole words only: "fee" must not match "feel".
      if (text.includes(normalise(keyword))) score += keyword.length;
    }
    if (score > bestScore) {
      best = topic;
      bestScore = score;
    }
  }
  return best;
}
