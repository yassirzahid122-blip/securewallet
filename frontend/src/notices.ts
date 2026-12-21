import type { Go, View } from "./App";
import type { Notice } from "./api";
import { formatMad } from "./money";

const someone = (name: string | null | undefined) => name ?? "Someone";
const money = (notice: Notice) => formatMad(notice.amount ?? 0);

/** What a notice says, in a short sentence. */
export function noticeText(notice: Notice): string {
  switch (notice.kind) {
    case "money_received":
      return `${someone(notice.name)} sent you ${money(notice)}`;
    case "request_received":
      return `${someone(notice.name)} asked you for ${money(notice)}`;
    case "request_paid":
      return `${someone(notice.name)} paid your request for ${money(notice)}`;
    case "check_approved":
      return `Your check for ${money(notice)} was approved`;
    case "check_rejected":
      return `Your check for ${money(notice)} wasn't accepted`;
    case "message_answered":
      return "The bank answered your message";
  }
}

/** Where opening a notice takes you. */
export function noticeView(notice: Notice): View {
  switch (notice.kind) {
    case "money_received":
    case "request_paid":
    case "check_approved":
      return notice.wallet_id ? { page: "account", id: notice.wallet_id } : { page: "dashboard" };
    case "request_received":
      return { page: "payments", tab: "requests" };
    case "check_rejected":
      return { page: "deposit" };
    case "message_answered":
      return { page: "help", tab: "messages" };
  }
}

export type { Go };
