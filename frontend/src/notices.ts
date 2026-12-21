import type { Go, View } from "./App";
import type { Notice } from "./api";
import { t } from "./i18n";
import { formatMad } from "./money";

const someone = (name: string | null | undefined) => name ?? t("Someone");
const money = (notice: Notice) => formatMad(notice.amount ?? 0);

/** What a notice says, in a short sentence. */
export function noticeText(notice: Notice): string {
  switch (notice.kind) {
    case "money_received":
      return t("{name} sent you {amount}", { name: someone(notice.name), amount: money(notice) });
    case "request_received":
      return t("{name} asked you for {amount}", { name: someone(notice.name), amount: money(notice) });
    case "request_paid":
      return t("{name} paid your request for {amount}", { name: someone(notice.name), amount: money(notice) });
    case "check_approved":
      return t("Your check for {amount} was approved", { amount: money(notice) });
    case "check_rejected":
      return t("Your check for {amount} wasn't accepted", { amount: money(notice) });
    case "message_answered":
      return t("The bank answered your message");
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
