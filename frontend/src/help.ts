// Built-in help: ready answers to the questions customers ask most, found by keywords.
//
// No AI and no server call: the answers are written here, so they're always right about
// this bank's own rules (limits, check holds) and cost nothing to run. When nothing
// matches, the help page offers to send the question to the bank as a secure message.

import { msg } from "./i18n";

export type HelpTarget = "transfer" | "deposit" | "settings" | "messages" | "dashboard";

export type HelpTopic = {
  id: string;
  question: string;
  answer: string;
  keywords: string[]; // English, French and Arabic: people ask in any of them
  action?: { label: string; target: HelpTarget };
};

export const TOPICS: HelpTopic[] = [
  {
    id: "transfer-own",
    question: msg("How do I move money between my accounts?"),
    answer: msg("Go to Transfer, pick the account to take it from, choose \"My accounts\" and the account to put it in. It arrives at once, any time of day, and costs nothing."),
    keywords: ["move", "between", "my accounts", "savings", "own account", "save money", "put aside", "virement", "entre mes comptes", "épargne", "mettre de côté", "transférer", "تحويل", "بين حساباتي", "ادخار", "توفير", "حساب التوفير"],
    action: { label: msg("Make a transfer"), target: "transfer" },
  },
  {
    id: "transfer-someone",
    question: msg("How do I send money to someone?"),
    answer: msg("Go to Transfer, choose \"Someone else\" and enter their account number. Before anything is sent you'll see the name on that account, so you can check it's the right person. Payments arrive at once."),
    keywords: ["send", "pay", "transfer", "someone", "friend", "account number", "payment", "envoyer", "payer", "virement", "quelqu'un", "numéro de compte", "ami", "إرسال", "أرسل", "دفع", "تحويل", "رقم الحساب", "صديق"],
    action: { label: msg("Send money"), target: "transfer" },
  },
  {
    id: "deposit-how",
    question: msg("How do I deposit a check?"),
    answer: msg("Go to Deposit, choose the account, enter the amount written on the check and add a photo of each side. Write \"For mobile deposit only\" on the back first. Photos must be JPEG or PNG, up to 5 MB each."),
    keywords: ["deposit", "check", "cheque", "photo", "picture", "scan", "déposer", "dépôt", "chèque", "photo", "إيداع", "شيك", "شيكات", "صورة"],
    action: { label: msg("Deposit a check"), target: "deposit" },
  },
  {
    id: "deposit-wait",
    question: msg("When will my check money be available?"),
    answer: msg("A check stays \"Pending\" until the bank has looked at it, usually within one business day. As soon as it's approved, the money is in your account and the check shows \"Approved\" on the Deposit page."),
    keywords: ["pending", "when", "available", "how long", "hold", "waiting", "approved", "clear", "cleared", "check clear", "en attente", "quand", "disponible", "combien de temps", "approuvé", "متى", "قيد المراجعة", "انتظار", "متاح", "الموافقة"],
    action: { label: msg("See my checks"), target: "deposit" },
  },
  {
    id: "deposit-rejected",
    question: msg("Why was my check rejected?"),
    answer: msg("The reason is written under the check on the Deposit page: most often a blurry photo, an amount that doesn't match the check, or a missing signature. No money moved, and you can deposit the same check again."),
    keywords: ["rejected", "refused", "declined", "denied", "blurry", "rejeté", "refusé", "flou", "رفض", "مرفوض", "ضبابية"],
    action: { label: msg("See my checks"), target: "deposit" },
  },
  {
    id: "open-account",
    question: msg("Can I open another account?"),
    answer: msg("Yes. On the Dashboard, choose \"Open an account\", pick checking or savings and give it a name, like \"Holidays\". You can have up to 5 accounts, and each one has its own number and history."),
    keywords: ["open", "new account", "another account", "second account", "savings account", "goal", "ouvrir", "nouveau compte", "autre compte", "compte épargne", "فتح", "حساب جديد", "حساب آخر"],
    action: { label: msg("Go to the dashboard"), target: "dashboard" },
  },
  {
    id: "limits",
    question: msg("Are there limits on what I can send?"),
    answer: msg("You can send up to what's in the account, and up to 1,000,000.00 MAD in one transfer. A single check can be up to 50,000.00 MAD."),
    keywords: ["limit", "maximum", "max", "large", "big payment", "5,000", "5000", "how much", "plafond", "limite", "maximum", "combien", "حد", "الحد الأقصى", "كم"],
    action: { label: msg("Make a transfer"), target: "transfer" },
  },
  {
    id: "password",
    question: msg("How do I change my password?"),
    answer: msg("In Settings, under Password. Changing it logs you out everywhere, so anyone using your old password is signed out too. Use at least 12 characters."),
    keywords: ["password", "change password", "reset", "forgot", "mot de passe", "changer", "oublié", "كلمة المرور", "كلمة السر", "تغيير", "نسيت"],
    action: { label: msg("Open Settings"), target: "settings" },
  },
  {
    id: "locked",
    question: msg("My account is locked"),
    answer: msg("After 5 wrong passwords or codes in a row, logging in is paused for 15 minutes to stop someone guessing. Wait, then try again. If it keeps happening and it wasn't you, change your password and message us."),
    keywords: ["locked", "lock", "blocked", "can't log in", "cannot log in", "wrong password", "too many", "bloqué", "verrouillé", "impossible de me connecter", "مقفل", "محظور", "لا أستطيع الدخول"],
    action: { label: msg("Message the bank"), target: "messages" },
  },
  {
    id: "frozen",
    question: msg("Why is my account frozen?"),
    answer: msg("The bank froze it after a payment looked unusual. You can still see your money, but you can't send any. Send us a message and we'll look at it with you."),
    keywords: ["frozen", "freeze", "suspended", "can't send", "cannot send", "gelé", "suspendu", "مجمد", "تجميد", "موقوف"],
    action: { label: msg("Message the bank"), target: "messages" },
  },
  {
    id: "fraud",
    question: msg("I see a payment I don't recognise"),
    answer: msg("Change your password in Settings first: that logs out every device. Then send us a message with the date and amount of the payment, and we'll investigate it."),
    keywords: ["fraud", "don't recognise", "don't recognize", "unknown payment", "scam", "hacked", "stolen", "suspicious", "fraude", "inconnu", "arnaque", "piraté", "volé", "suspect", "احتيال", "مشبوه", "لا أعرف", "سرقة", "اختراق"],
    action: { label: msg("Message the bank"), target: "messages" },
  },
  {
    id: "statement",
    question: msg("How do I get a statement?"),
    answer: msg("Open an account from the Dashboard and choose \"Statement\". It downloads the movements you see, filters included, as a spreadsheet file. Each payment also has a receipt you can print."),
    keywords: ["statement", "csv", "excel", "spreadsheet", "export", "receipt", "history", "relevé", "historique", "reçu", "exporter", "كشف", "كشف الحساب", "سجل", "إيصال"],
    action: { label: msg("Go to the dashboard"), target: "dashboard" },
  },
  {
    id: "fees",
    question: msg("Are there any fees?"),
    answer: msg("No. Accounts, transfers and check deposits are all free."),
    keywords: ["fee", "fees", "charge", "cost", "price", "free", "frais", "coût", "prix", "gratuit", "رسوم", "عمولة", "تكلفة", "مجاني"],
  },
  {
    id: "contact",
    question: msg("How do I talk to someone at the bank?"),
    answer: msg("Send a secure message from the Messages tab on this page. It goes straight to our team, and the answer appears in the same conversation."),
    keywords: ["talk", "speak", "person", "human", "agent", "contact", "call", "phone number", "message", "support", "parler", "conseiller", "contacter", "appeler", "message", "التحدث", "موظف", "اتصال", "تواصل", "رسالة"],
    action: { label: msg("Message the bank"), target: "messages" },
  },
];

/** The questions shown as buttons before the customer types anything. */
export const SUGGESTED = ["transfer-own", "deposit-how", "deposit-wait", "password", "contact"];

function normalise(text: string): string {
  return ` ${text
    .toLowerCase()
    .normalize("NFD")
    .replace(/\p{M}/gu, "") // accents and Arabic vowel marks: "relevé" matches "releve"
    .replace(/[’']/g, "'")
    .replace(/[^\p{L}\p{N}',]+/gu, " ")
    .trim()} `;
}

// Arabic joins words to "the", "and", "with" (الحساب, وكشف, بالشيك): its keywords match
// inside a word. Latin keywords match whole words only, so "fee" never matches "feel".
const ARABIC = /\p{Script=Arabic}/u;

/**
 * The topic that best matches a question, or null. Each keyword found counts; longer
 * keywords count more, so a specific phrase beats a short word that happens to match.
 */
export function findTopic(question: string, topics: HelpTopic[] = TOPICS): HelpTopic | null {
  const text = normalise(question);
  let best: HelpTopic | null = null;
  let bestScore = 0;
  for (const topic of topics) {
    let score = 0;
    for (const keyword of topic.keywords) {
      const wanted = ARABIC.test(keyword) ? normalise(keyword).trim() : normalise(keyword);
      if (text.includes(wanted)) score += keyword.length;
    }
    if (score > bestScore) {
      best = topic;
      bestScore = score;
    }
  }
  return best;
}
