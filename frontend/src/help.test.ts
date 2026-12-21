import { describe, expect, it } from "vitest";

import { findTopic, SUGGESTED, TOPICS } from "./help";

describe("findTopic", () => {
  it.each([
    ["How do I put money in my savings?", "transfer-own"],
    ["deposit a cheque", "deposit-how"],
    ["How long until my check is available?", "deposit-wait"],
    ["when will my check clear?", "deposit-wait"],
    ["Why was my check REJECTED", "deposit-rejected"],
    ["I want to talk to a human", "contact"],
    ["Comment déposer un cheque ?", "deposit-how"],
    ["Pourquoi mon compte est gelé", "frozen"],
    ["Y a-t-il des frais ?", "fees"],
    ["كيف أودع شيكا؟", "deposit-how"],
    ["هل توجد رسوم؟", "fees"],
    ["لماذا حسابي مجمد", "frozen"],
    ["أريد كشف الحساب", "statement"],
    ["there's a payment I don't recognise", "fraud"],
    ["Are there fees?", "fees"],
  ])("answers %j with %s", (question, id) => {
    expect(findTopic(question)?.id).toBe(id);
  });

  it("matches whole words only", () => {
    expect(findTopic("I feel great")).toBeNull();
  });

  it("returns null when nothing matches", () => {
    expect(findTopic("What's the weather in Rabat?")).toBeNull();
  });

  it("only suggests topics that exist", () => {
    const ids = TOPICS.map((topic) => topic.id);
    expect(SUGGESTED.every((id) => ids.includes(id))).toBe(true);
  });
});
